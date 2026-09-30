"""The vendor email a recruiter sends to apply a consultant by email (BS5).

The draft is built only from what's on file: the consultant's profile, the requirement and the
submission. A line whose value isn't known is left out rather than guessed (rule 6). The
recruiter edits the draft before sending; what they send is stored as sent.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.modules.candidates.models import Candidate, RateUnit, WorkAuthorization
from app.modules.jobs.models import JobOrder
from app.modules.submissions.models import Submission

WORK_AUTH_LABELS = {
    WorkAuthorization.US_CITIZEN: "US Citizen",
    WorkAuthorization.GREEN_CARD: "Green Card",
    WorkAuthorization.GC_EAD: "GC EAD",
    WorkAuthorization.H1B: "H1B",
    WorkAuthorization.H4_EAD: "H4 EAD",
    WorkAuthorization.L2_EAD: "L2 EAD",
    WorkAuthorization.OPT_EAD: "OPT EAD",
    WorkAuthorization.STEM_OPT_EAD: "STEM OPT EAD",
    WorkAuthorization.CPT: "CPT",
    WorkAuthorization.TN: "TN",
    WorkAuthorization.OTHER: "Other",
}
MAX_SKILLS = 8


@dataclass(frozen=True, slots=True)
class EmailDraft:
    to: str | None
    subject: str
    body: str


@dataclass(frozen=True, slots=True)
class Sender:
    name: str
    email: str
    agency_name: str


def work_auth_label(value: WorkAuthorization | str | None) -> str | None:
    if not value:
        return None
    return WORK_AUTH_LABELS.get(WorkAuthorization(value))


def rate_text(amount: Decimal | None, unit: RateUnit | str | None) -> str | None:
    if amount is None or unit is None:
        return None
    number = f"{amount:,.2f}".removesuffix(".00")
    return f"${number}/hr" if RateUnit(unit) == RateUnit.HOUR else f"${number}/yr"


def _location(candidate: Candidate) -> str | None:
    place = ", ".join(part for part in (candidate.city, candidate.state) if part)
    notes = []
    if candidate.remote_only:
        notes.append("remote only")
    elif candidate.relocation_ok:
        notes.append("open to relocation")
    if not place and not notes:
        return None
    return " · ".join(filter(None, [place, *notes]))


def matching_skills(candidate: Candidate, job: JobOrder) -> list[str]:
    """The consultant's own skills that the requirement asks for, must-haves first."""
    wanted = [*job.must_have_skills, *job.nice_to_have_skills]
    have = {skill.casefold(): skill for skill in candidate.skills}
    found: list[str] = []
    for skill in wanted:
        match = have.get(skill.casefold())
        if match and match not in found:
            found.append(match)
    return found[:MAX_SKILLS]


def first_name(full_name: str) -> str:
    return full_name.split()[0] if full_name.split() else full_name


def vendor_email_draft(
    *,
    candidate: Candidate,
    job: JobOrder,
    submission: Submission,
    sender: Sender,
    vendor_contact_name: str | None,
) -> EmailDraft:
    title = job.title or "your requirement"
    rate = rate_text(submission.rate_submitted, submission.rate_unit)
    visa = work_auth_label(candidate.work_authorization)
    # "$65/hr C2C": the terms only go with a rate.
    rate_line = " ".join(filter(None, [rate, "C2C" if job.c2c_allowed else None])) if rate else None

    subject_parts = [title, candidate.full_name, visa, rate_line]
    subject = " – ".join(part for part in subject_parts if part)[:300]

    facts = [
        ("Consultant", candidate.full_name),
        ("Current title", candidate.title),
        ("Location", _location(candidate)),
        ("Work authorization", visa),
        (
            "Experience",
            f"{candidate.years_experience.normalize():f} years"
            if candidate.years_experience is not None
            else None,
        ),
        ("Skills", ", ".join(matching_skills(candidate, job)) or None),
        ("Rate", rate_line),
        ("Availability", candidate.availability),
        ("End client", submission.end_client),
    ]
    greeting = f"Hi {first_name(vendor_contact_name)}," if vendor_contact_name else "Hi,"
    lines = [
        greeting,
        "",
        f"Please find attached the resume of {candidate.full_name} for the {title} role.",
        "",
        *(f"{label}: {value}" for label, value in facts if value),
    ]
    if submission.rtr_confirmed_at is not None:
        lines += [
            "",
            f"{first_name(candidate.full_name)} has given {sender.agency_name} the right to "
            "represent them for this role.",
        ]
    lines += ["", "Thanks,", sender.name, sender.agency_name, sender.email]
    return EmailDraft(to=submission.vendor_contact_email, subject=subject, body="\n".join(lines))
