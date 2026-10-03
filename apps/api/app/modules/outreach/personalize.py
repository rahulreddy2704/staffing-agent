"""The AI's one-line personal note (prompt `outreach_personalize`), grounded in the resume.

- The model reads matching's scrubbed profile (profile.py): no name, contact details,
  location, work authorization or protected attributes, under an opaque key.
- The note must cite evidence: every phrase it lists must be in the profile, every number in
  the note must be in the profile, and it may not credit a must-have the resume doesn't show
  (rule 6: never invent experience). It also may not mention pay or promise anything.
- Any failure returns None and the message goes out without the note.
"""

import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.llm import LLMError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.core.config import get_settings
from app.modules.jobs.models import JobOrder
from app.modules.matching import profile, skills
from app.modules.matching.filters import JobCriteria
from app.modules.matching.pipeline import load_facts
from app.modules.matching.scoring import RuleScore, score
from app.modules.outreach.models import Channel

logger = logging.getLogger(__name__)

PROMPT_NAME = "outreach_personalize"
MAX_NOTE = {Channel.SMS: 140, Channel.EMAIL: 280}
_FORBIDDEN = re.compile(
    r"\$|\bsalary\b|\bpay\b|\bguarantee|\boffer\b|\bpromise|\b(?:he|she|his|her)\b", re.I
)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


class PersonalNoteOutput(StructuredOutput):
    note: str
    evidence: list[str]


@dataclass(frozen=True, slots=True)
class Note:
    text: str
    prompt_id: str
    model: str


@dataclass(frozen=True, slots=True)
class NoteInput:
    job_section: str
    profile: str
    rule: RuleScore


def note_input(db: Session, job: JobOrder, candidate_id: uuid.UUID) -> NoteInput | None:
    criteria = JobCriteria.from_job(job)
    facts, names = load_facts(db, criteria, [candidate_id], {})
    if not facts:
        return None
    rule = score(criteria, facts[0])
    text = profile.candidate_profile("c01", facts[0], rule, names.get(candidate_id, ()))
    return NoteInput(profile.job_section(criteria), text, rule)


def _claims_missing(note: str, rule: RuleScore) -> bool:
    text = skills.normalize_text(note)
    missing = [item.skill for item in rule.coverage if item.kind == "must" and not item.found]
    return any(
        f" {form} " in text
        for skill in missing
        for form in skills.spellings(skills.canonical(skill))
    )


def grounded(output: PersonalNoteOutput, data: NoteInput, channel: Channel) -> str | None:
    note = " ".join(output.note.split())
    if not note or len(note) > MAX_NOTE[channel] or _FORBIDDEN.search(note):
        return None
    source = skills.normalize_text(data.profile)
    evidence = [e for e in output.evidence if e.strip()]
    if not evidence or any(skills.normalize_text(e) not in source for e in evidence):
        return None
    if any(number not in data.profile for number in _NUMBER.findall(note)):
        return None
    if _claims_missing(note, data.rule):
        return None
    return note


def write_note(data: NoteInput, channel: Channel) -> Note | None:
    prompt = load_prompt(PROMPT_NAME)
    message = "\n\n".join(
        [
            data.job_section,
            data.profile,
            f"Channel: {channel.value}; at most {MAX_NOTE[channel]} characters.",
        ]
    )
    try:
        result = get_llm().structured(
            PersonalNoteOutput,
            message,
            system=prompt,
            model=get_settings().llm_outreach_model,
            effort="low",
            max_tokens=1_000,
        )
    except LLMError as exc:
        logger.info("personal note skipped: %s", type(exc).__name__)
        return None
    note = grounded(result.output, data, channel)
    if note is None:
        logger.info("personal note dropped: not grounded in the profile")
        return None
    return Note(note, prompt.id, result.model)
