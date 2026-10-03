"""The screening script: standard questions, 3-5 skill questions from the job's must-haves
(written by the AI, prompt `prescreen_questions`, or by a template without it), the agency's
own questions, and the right to represent last.

Each question is a dict stored on the screen: {key, kind, text, skill, options}.
"""

import logging
from dataclasses import dataclass
from typing import Any

from app.ai.llm import LLMError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.core.config import get_settings
from app.modules.jobs.models import JobOrder, RemoteType
from app.modules.matching import profile
from app.modules.matching.filters import JobCriteria
from app.modules.prescreen.agency_settings import PrescreenSettings
from app.modules.prescreen.answers import FORBIDDEN

logger = logging.getLogger(__name__)

PROMPT_NAME = "prescreen_questions"
MIN_SKILLS, MAX_SKILLS = 3, 5
MAX_QUESTION = 200
YES_NO = ["Yes", "No"]


@dataclass(frozen=True, slots=True)
class ScriptInput:
    """What the script needs from the job, read inside a session."""

    title: str
    skills: list[str]
    place: str | None
    remote_type: str | None
    yearly: bool
    job_section: str
    agency_name: str
    custom: list[str]


@dataclass(frozen=True, slots=True)
class Script:
    questions: list[dict[str, Any]]
    prompt_id: str | None = None
    model: str | None = None


def skills_for(job: JobOrder) -> list[str]:
    """The must-haves first; nice-to-haves only to reach three."""
    chosen: list[str] = []
    for skill in [*(job.must_have_skills or []), *(job.nice_to_have_skills or [])]:
        if skill.lower() not in {s.lower() for s in chosen}:
            chosen.append(skill)
        must_done = len(chosen) >= len(job.must_have_skills or [])
        if len(chosen) >= MAX_SKILLS or (must_done and len(chosen) >= MIN_SKILLS):
            break
    return chosen


def script_input(job: JobOrder, agency_name: str, settings: PrescreenSettings) -> ScriptInput:
    place = ", ".join(part for part in (job.city, job.state) if part) or None
    yearly = (job.rate_unit.value if job.rate_unit else None) == "year" or (
        job.rate_unit is None and job.pay_rate_max is not None and job.pay_rate_max >= 1_000
    )
    return ScriptInput(
        title=job.title or "this",
        skills=skills_for(job),
        place=place,
        remote_type=job.remote_type.value if job.remote_type else None,
        yearly=yearly,
        job_section=profile.job_section(JobCriteria.from_job(job)),
        agency_name=agency_name,
        custom=list(settings.questions),
    )


def _q(key: str, kind: str, text: str, options: list[str], skill: str | None = None) -> dict:
    return {"key": key, "kind": kind, "text": text, "skill": skill, "options": options}


def skill_question(skill: str) -> str:
    return (
        f"How much hands-on experience do you have with {skill}? "
        "Tell me about a recent project where you used it."
    )


class SkillQuestion(StructuredOutput):
    skill: str
    question: str


class SkillQuestions(StructuredOutput):
    questions: list[SkillQuestion]


def _ai_questions(data: ScriptInput) -> tuple[dict[str, str], str | None, str | None]:
    """{skill: question} from the AI, keeping only safe, well-formed ones."""
    if not data.skills:
        return {}, None, None
    prompt = load_prompt(PROMPT_NAME)
    user = data.job_section + "\n\n<skills>\n" + "\n".join(data.skills) + "\n</skills>"
    try:
        result = get_llm().structured(
            SkillQuestions,
            user,
            system=prompt,
            model=get_settings().llm_outreach_model,
            effort="low",
            max_tokens=1_000,
        )
    except LLMError as exc:
        logger.info("pre-screen questions by template: %s", type(exc).__name__)
        return {}, None, None
    if not isinstance(result.output, SkillQuestions):
        return {}, None, None
    wanted = {skill.lower(): skill for skill in data.skills}
    written: dict[str, str] = {}
    for item in result.output.questions:
        skill = wanted.get(item.skill.strip().lower())
        text = " ".join(item.question.split())
        if (
            skill
            and len(text) <= MAX_QUESTION
            and text.endswith("?")
            and not FORBIDDEN.search(text)
        ):
            written.setdefault(skill, text)
    if not written:
        return {}, None, None
    return written, prompt.id, result.model


def build(data: ScriptInput) -> Script:
    questions = [
        _q("interest", "interest", f"Are you still interested in the {data.title} role?", YES_NO),
        _q(
            "availability",
            "availability",
            "If it works out, how soon could you start?",
            ["Right away", "In 2 weeks", "In a month"],
        ),
        _q(
            "rate",
            "rate",
            "What annual salary are you looking for?"
            if data.yearly
            else "What hourly rate are you looking for?",
            [],
        ),
        _q(
            "work_auth",
            "work_auth",
            "Are you legally authorized to work in the United States?",
            YES_NO,
        ),
        _q(
            "sponsorship",
            "sponsorship",
            "Will you now or in the future need visa sponsorship to work in the US?",
            YES_NO,
        ),
    ]
    if data.place and data.remote_type != RemoteType.REMOTE.value:
        arrangement = {"onsite": "on site", "hybrid": "hybrid"}.get(data.remote_type or "", "")
        where = f"{arrangement} in {data.place}" if arrangement else f"in {data.place}"
        questions.append(
            _q(
                "location",
                "location",
                f"This role is {where}. Can you work there, or are you open to relocating?",
                YES_NO,
            )
        )
    written, prompt_id, model = _ai_questions(data)
    for index, skill in enumerate(data.skills, start=1):
        text = written.get(skill) or skill_question(skill)
        questions.append(_q(f"skill_{index}", "skill", text, [], skill))
    for index, text in enumerate(data.custom, start=1):
        questions.append(_q(f"custom_{index}", "custom", text, []))
    questions.append(
        _q(
            "rtr",
            "rtr",
            f"Last one: do you agree to let {data.agency_name} represent you for this role, and "
            "confirm no other agency has already submitted you for it?",
            YES_NO,
        )
    )
    return Script(questions, prompt_id, model)
