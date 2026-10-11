"""The hotlist's AI rerank (prompt `hotlist_rerank`): one consultant against their best jobs.

- The model reads the consultant's scrubbed profile (matching/profile.py, no key needed since
  there's one consultant) and each job under an opaque key (r01, r02), with what the text
  search found and didn't find for that job's requirements.
- Outputs are validated as in C3: every key back exactly once, scores clamped, text capped,
  and a strength that credits a must-have the consultant doesn't show is dropped (rule 6).
- An assessment is reused while the prompt, the consultant's profile and the job are unchanged
  (assessed_sha256), so a refresh only sends the pairs that are new or changed.
- Batches from every consultant in a run go out in parallel. If any batch for a consultant
  fails, that consultant's whole list uses the rules score, so one list never mixes scales.
"""

import hashlib
import logging
import uuid
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from app.ai.llm import LLMError, LLMNotConfiguredError, LLMUnavailableError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.core.config import get_settings
from app.modules.hotlists.ranking import Ranked
from app.modules.matching import profile
from app.modules.matching.filters import JobCriteria
from app.modules.matching.rerank import Assessment, CandidateAssessment, ground
from app.modules.matching.scoring import CandidateFacts, RuleScore

logger = logging.getLogger(__name__)

PROMPT_NAME = "hotlist_rerank"
BATCH_SIZE = 10
MAX_PARALLEL = 8
RERANK_EFFORT = "low"
RERANK_MAX_TOKENS = 6_000
MAX_JOB_TEXT = 2_000


class HotlistRerankOutput(StructuredOutput):
    # key is the requirement's key (r01); the same shape as C3's candidate assessments.
    assessments: list[CandidateAssessment]


class Unavailable(Exception):
    """The AI couldn't rank this consultant's list; the message is the run's warning."""


def consultant_section(facts: CandidateFacts, name_tokens: Iterable[str]) -> str:
    return "\n".join(["<consultant>", *profile.profile_lines(facts, name_tokens), "</consultant>"])


def requirement_body(criteria: JobCriteria, rule: RuleScore) -> str:
    """A job as the AI reads it, without its key (so the text is the same in any position)."""
    lines = [f"Title: {criteria.title}"]
    if criteria.must_have:
        lines.append("Must-have requirements: " + "; ".join(criteria.must_have))
    if criteria.nice_to_have:
        lines.append("Nice to have: " + "; ".join(criteria.nice_to_have))
    if criteria.min_years is not None:
        lines.append(f"Minimum experience: {float(criteria.min_years):g} years")
    if criteria.employment_type is not None:
        lines.append(f"Employment: {criteria.employment_type.value.replace('_', ' ')}")
    if criteria.remote_type is not None:
        lines.append(f"Work arrangement: {criteria.remote_type.value}")
    if criteria.description:
        lines.append("Posting text:\n" + criteria.description[:MAX_JOB_TEXT])
    lines += profile.coverage_lines(rule, "the consultant's")
    return "\n".join(lines)


def assessment_key(consultant: str, body: str) -> str:
    """What an assessment depends on; an unchanged key means it can be reused."""
    prompt = load_prompt(PROMPT_NAME)
    text = f"{prompt.id}\n{prompt.sha256}\n{consultant}\n{body}"
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Pending:
    """One consultant's jobs to assess: the ones without a reusable assessment."""

    consultant_id: uuid.UUID
    consultant: str
    items: list[tuple[Ranked, str, str]]  # (entry, body, key)


@dataclass(frozen=True, slots=True)
class Outcome:
    # job id -> (assessment, assessed_sha256); empty when the consultant fell back to rules.
    assessments: dict[uuid.UUID, tuple[Assessment, str]]
    warning: str | None
    model: str | None


def _batch(consultant: str, batch: list[tuple[Ranked, str, str]]) -> tuple[dict, str]:
    prompt = load_prompt(PROMPT_NAME)
    keyed = [(f"r{index:02d}", item) for index, item in enumerate(batch, start=1)]
    message = "\n\n".join(
        [consultant]
        + [f'<requirement key="{key}">\n{body}\n</requirement>' for key, (_, body, _) in keyed]
    )
    result = get_llm().structured(
        HotlistRerankOutput,
        message,
        system=prompt,
        model=get_settings().llm_rerank_model,
        effort=RERANK_EFFORT,
        max_tokens=RERANK_MAX_TOKENS,
    )
    wanted = dict(keyed)
    returned = [a for a in result.output.assessments if a.key in wanted]
    by_key = {a.key: a for a in returned}
    if set(by_key) != set(wanted) or len(returned) != len(wanted):
        raise Unavailable("The AI skipped some jobs, so this list is ranked by rules.")
    assessed = {}
    for key, (entry, _, digest) in keyed:
        assessed[entry.job.id] = (ground(by_key[key], entry.rule), digest)
    return assessed, result.model


def _warning(exc: Exception) -> str:
    if isinstance(exc, Unavailable):
        return str(exc)
    if isinstance(exc, LLMNotConfiguredError):
        return "AI ranking isn't set up (ask your administrator), so jobs are ranked by rules."
    if isinstance(exc, LLMUnavailableError):
        return "The AI service is busy, so jobs are ranked by rules. Refresh to try again."
    return "The AI couldn't rank these jobs, so they're ranked by rules."


def rerank(pending: list[Pending]) -> dict[uuid.UUID, Outcome]:
    """Assess every consultant's pending jobs in parallel batches. Never raises for AI errors:
    a consultant whose batches failed gets an Outcome with a warning and no assessments."""
    tasks = [
        (p, p.items[start : start + BATCH_SIZE])
        for p in pending
        for start in range(0, len(p.items), BATCH_SIZE)
    ]
    results: dict[uuid.UUID, list[tuple[dict, str] | Exception]] = {
        p.consultant_id: [] for p in pending
    }
    if tasks:

        def run(
            task: tuple[Pending, list[tuple[Ranked, str, str]]],
        ) -> tuple[dict, str] | Exception:
            owner, batch = task
            try:
                return _batch(owner.consultant, batch)
            except (LLMError, Unavailable) as exc:
                if not isinstance(exc, LLMNotConfiguredError | Unavailable):
                    logger.warning("hotlist rerank failed: %s", type(exc).__name__)
                return exc

        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(tasks))) as pool:
            for (owner, _), result in zip(tasks, pool.map(run, tasks), strict=True):
                results[owner.consultant_id].append(result)
    outcomes = {}
    for consultant_id, parts in results.items():
        failure = next((part for part in parts if isinstance(part, Exception)), None)
        if failure is not None:
            outcomes[consultant_id] = Outcome({}, _warning(failure), None)
            continue
        assessed: dict[uuid.UUID, tuple[Assessment, str]] = {}
        model = None
        for part in parts:
            assert not isinstance(part, Exception)
            batch_assessed, model = part
            assessed.update(batch_assessed)
        outcomes[consultant_id] = Outcome(assessed, None, model)
    return outcomes
