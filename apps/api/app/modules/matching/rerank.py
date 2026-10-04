"""Stage 3, the AI rerank (prompt `match_rerank`): a 0-100 score and reasons for the top
candidates, in parallel batches so a run stays within its time budget.

- The model reads profile.py's scrubbed profiles under opaque keys, never a resume.
- Outputs are validated: every key in a batch must come back exactly once, scores are clamped
  to 0-100, and text is length-capped.
- Grounding: a strength that credits a must-have the candidate's resume and skills don't show
  is dropped (rule 6: never invent experience).
- If any batch fails, the whole run falls back to the rules score, so one list never mixes
  two scales. RerankUnavailable says why, for the run's warning.
"""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from pydantic import field_validator

from app.ai.llm import LLMError, LLMNotConfiguredError, LLMUnavailableError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.core.config import get_settings
from app.modules.matching import profile, skills
from app.modules.matching.filters import JobCriteria
from app.modules.matching.scoring import CandidateFacts, RuleScore

logger = logging.getLogger(__name__)

PROMPT_NAME = "match_rerank"
RERANK_LIMIT = 30
BATCH_SIZE = 5
MAX_PARALLEL = 6
RERANK_EFFORT = "low"
RERANK_MAX_TOKENS = 4_000
MAX_SUMMARY = 160
MAX_POINTS = 3
MAX_POINT_CHARS = 120


class CandidateAssessment(StructuredOutput):
    key: str
    score: int
    summary: str
    strengths: list[str]
    gaps: list[str]

    @field_validator("score")
    @classmethod
    def _clamp(cls, value: int) -> int:
        return max(0, min(100, value))

    @field_validator("summary")
    @classmethod
    def _summary(cls, value: str) -> str:
        return " ".join(value.split())[:MAX_SUMMARY]

    @field_validator("strengths", "gaps")
    @classmethod
    def _points(cls, values: list[str]) -> list[str]:
        points = [" ".join(v.split())[:MAX_POINT_CHARS] for v in values if v.strip()]
        return points[:MAX_POINTS]


class RerankOutput(StructuredOutput):
    assessments: list[CandidateAssessment]


@dataclass(frozen=True, slots=True)
class Assessment:
    score: int
    summary: str
    strengths: list[str]
    gaps: list[str]
    dropped: list[str]


@dataclass(frozen=True, slots=True)
class RerankResult:
    assessments: dict[uuid.UUID, Assessment]
    prompt_id: str
    model: str


class RerankUnavailable(Exception):
    """The AI couldn't rank this run; the message is shown as the run's warning."""


@dataclass(frozen=True, slots=True)
class Entry:
    facts: CandidateFacts
    rule: RuleScore
    name_tokens: tuple[str, ...]


def _claims_missing(strength: str, rule: RuleScore) -> bool:
    text = skills.normalize_text(strength)
    missing = [item.skill for item in rule.coverage if item.kind == "must" and not item.found]
    return any(
        f" {form} " in text
        for skill in missing
        for form in skills.spellings(skills.canonical(skill))
    )


def ground(assessment: CandidateAssessment, rule: RuleScore) -> Assessment:
    """Drop strengths that credit a must-have the candidate doesn't show (hotlists use it too)."""
    kept, dropped = [], []
    for strength in assessment.strengths:
        (dropped if _claims_missing(strength, rule) else kept).append(strength)
    return Assessment(assessment.score, assessment.summary, kept, assessment.gaps, dropped)


def _rank_batch(
    criteria: JobCriteria, batch: list[tuple[str, Entry]]
) -> tuple[dict[str, CandidateAssessment], str]:
    prompt = load_prompt(PROMPT_NAME)
    message = "\n\n".join(
        [profile.job_section(criteria)]
        + [profile.candidate_profile(key, e.facts, e.rule, e.name_tokens) for key, e in batch]
    )
    result = get_llm().structured(
        RerankOutput,
        message,
        system=prompt,
        model=get_settings().llm_rerank_model,
        effort=RERANK_EFFORT,
        max_tokens=RERANK_MAX_TOKENS,
    )
    keys = {key for key, _ in batch}
    returned = [a for a in result.output.assessments if a.key in keys]
    by_key = {a.key: a for a in returned}
    if set(by_key) != keys or len(returned) != len(keys):
        raise RerankUnavailable("The AI skipped some candidates, so they're ranked by rules.")
    return by_key, result.model


def rerank(criteria: JobCriteria, entries: list[Entry]) -> RerankResult:
    """Score `entries` (at most RERANK_LIMIT). Raises RerankUnavailable."""
    keyed = [(f"c{index:02d}", entry) for index, entry in enumerate(entries, start=1)]
    batches = [keyed[start : start + BATCH_SIZE] for start in range(0, len(keyed), BATCH_SIZE)]
    prompt = load_prompt(PROMPT_NAME)
    if not batches:
        raise ValueError("nothing to rerank")
    try:
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(batches))) as pool:
            results = list(pool.map(lambda batch: _rank_batch(criteria, batch), batches))
    except LLMNotConfiguredError:
        raise RerankUnavailable(
            "AI ranking isn't set up (ask your administrator), so candidates are ranked by rules."
        ) from None
    except LLMUnavailableError:
        raise RerankUnavailable(
            "The AI service is busy, so candidates are ranked by rules. Re-run to try again."
        ) from None
    except LLMError as exc:
        logger.warning("match rerank failed: %s", type(exc).__name__)
        raise RerankUnavailable(
            "The AI couldn't rank these candidates, so they're ranked by rules."
        ) from None

    assessments: dict[uuid.UUID, Assessment] = {}
    entry_by_key = dict(keyed)
    for by_key, _ in results:
        for key, assessment in by_key.items():
            entry = entry_by_key[key]
            assessments[entry.facts.id] = ground(assessment, entry.rule)
    return RerankResult(assessments, prompt.id, results[0][1])
