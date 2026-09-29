"""Tailoring: rules reorder only; AI rewrites are kept only when they trace to their sources."""

from types import SimpleNamespace

from app.ai.llm import LLMNotConfiguredError, LLMUnavailableError
from app.modules.preparation.models import TailoringMode
from app.modules.preparation.sections import read_base_resume
from app.modules.preparation.tailoring import (
    BulletRewrite,
    JobFocus,
    SummarySentence,
    TailorOutput,
    accept,
    order_skills,
    tailor,
)
from tests.modules.preparation.helpers import RESUME, SKILLS, WORK_HISTORY

FOCUS = JobFocus(
    title="Kafka Engineer",
    must_have=("Kafka", "Docker"),
    nice_to_have=("Jenkins",),
    description="Streaming platform team. Kafka, Docker, AWS, Terraform.",
)


def base():
    candidate = SimpleNamespace(
        full_name="Ravi Kumar", title="Java Developer", city="Dallas", state="TX", summary=None,
        skills=SKILLS, years_experience=8.4,
    )  # fmt: skip
    resume = SimpleNamespace(
        id="res-1", raw_text=RESUME,
        parsed_json={"work_history": WORK_HISTORY, "education": [], "certifications": []},
    )  # fmt: skip
    return read_base_resume(candidate, resume)


def bullets_of(content, role=0):
    return [(b["id"], b["text"]) for b in content["experience"][role]["bullets"]]


def test_skills_put_must_haves_first_then_nice_to_haves_then_the_rest():
    assert order_skills(SKILLS, FOCUS) == [
        "Kafka", "Docker", "Jenkins", "Java", "Spring Boot", "PostgreSQL",
    ]  # fmt: skip


def test_rules_mode_reorders_bullets_by_relevance_and_changes_no_words(llm):
    result = tailor(base(), FOCUS, use_ai=False)
    assert result.mode is TailoringMode.RULES
    content = result.content
    assert [i for i, _ in bullets_of(content)] == ["r0b2", "r0b0", "r0b1"]  # Kafka first
    assert [i for i, _ in bullets_of(content, 1)] == ["r1b1", "r1b0"]  # Jenkins first
    source = base()
    for entry in content["experience"]:
        for bullet in entry["bullets"]:
            assert bullet["text"] == source.piece(bullet["id"]).text
    assert [item["text"] for item in content["summary"]] == [p.text for p in source.summary]
    # Titles, employers and dates come from the parse.
    first = content["experience"][0]
    assert (first["title"], first["company"], first["start_date"], first["is_current"]) == (
        "Java Developer", "First Harbor Bank", "2021-01", True,
    )  # fmt: skip
    assert llm.calls == []


def test_without_an_api_key_tailoring_falls_back_to_rules_with_a_warning(llm):
    llm.handler = lambda text: LLMNotConfiguredError("no key")
    result = tailor(base(), FOCUS)
    assert result.mode is TailoringMode.RULES
    assert "no API key" in result.warning


def test_when_the_ai_is_down_tailoring_falls_back_to_rules(llm):
    llm.handler = lambda text: LLMUnavailableError("overloaded")
    result = tailor(base(), FOCUS)
    assert result.mode is TailoringMode.RULES
    assert "Try again" in result.warning


def test_the_model_sees_numbered_pieces_and_the_job(llm):
    llm.handler = lambda text: TailorOutput(summary=[], bullets=[])
    tailor(base(), FOCUS)
    [call] = llm.calls
    assert "[r0b2] Streamed account events to Kafka topics" in call["text"]
    assert "Must-have skills: Kafka, Docker" in call["text"]
    assert "Total years of experience: 8" in call["text"]
    # Contact details never reach the model.
    assert "@" not in call["text"]


def test_traced_rewrites_are_kept_and_untraced_ones_blocked():
    output = TailorOutput(
        summary=[
            SummarySentence(text="Java developer with 8 years building payment services.",
                            source_ids=["s0", "title"]),
            SummarySentence(text="Experienced with Kafka and Docker.", source_ids=["skills"]),
            # Invents AWS (the job wants it; the resume doesn't have it).
            SummarySentence(text="Runs Kafka on AWS.", source_ids=["skills"]),
            # Cites nothing.
            SummarySentence(text="Java developer.", source_ids=[]),
            # Cites a piece that doesn't exist.
            SummarySentence(text="Java developer.", source_ids=["r7b1"]),
        ],
        bullets=[
            BulletRewrite(id="r0b2", text="Streamed account events to Kafka topics for reporting."),
            # Kafka isn't in this role's bullet, title or environment: it's from another role.
            BulletRewrite(id="r1b0", text="Maintained internal billing tools in Java and Kafka."),
            BulletRewrite(id="r1b1", text="Led build and deployment automation with Jenkins."),
            BulletRewrite(id="r0b0", text="Developed payment microservices in Java and Spring Boot "
                                          "handling 3 million transactions a day."),
            BulletRewrite(id="r5b0", text="Built a data lake on AWS."),
            BulletRewrite(id="r0env", text="Environment: AWS"),
        ],
    )  # fmt: skip
    summary, rewrites, blocked = accept(base(), FOCUS, output)
    assert [item["text"] for item in summary] == [
        "Java developer with 8 years building payment services.",
        "Experienced with Kafka and Docker.",
    ]
    assert rewrites == {"r0b2": "Streamed account events to Kafka topics for reporting."}
    reasons = {(item["where"], item["reason"]) for item in blocked}
    assert ("summary", 'Adds "AWS", which isn\'t in the resume.') in reasons
    assert ("r1b0", 'Adds "Kafka", which isn\'t in the resume.') in reasons
    assert ("r1b1", 'Adds a claim ("led") that the resume doesn\'t make.') in reasons
    assert ("r0b0", 'Adds the number "3", which isn\'t in the resume.') in reasons
    assert ("r5b0", "There's no such bullet.") in reasons
    assert ("r0env", "There's no such bullet.") in reasons
    assert len(blocked) == 8


def test_a_blocked_bullet_keeps_its_original_wording(llm):
    original = base().piece("r1b1").text
    llm.handler = lambda text: TailorOutput(
        summary=[], bullets=[BulletRewrite(id="r1b1", text="Led a DevOps team of 12 engineers.")]
    )
    result = tailor(base(), FOCUS)
    assert result.mode is TailoringMode.AI
    assert dict(bullets_of(result.content, 1))["r1b1"] == original
    assert [item["where"] for item in result.blocked] == ["r1b1"]
    # With nothing traced for the summary, the base summary stays.
    assert [item["origin"] for item in result.content["summary"]] == ["base", "base"]
