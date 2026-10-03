"""The email that sends an approved submittal to the client contact (from the approver's own
mailbox). Built only from the pack's write-up; the approver edits it before sending. Red flags
from the pre-screen stay inside the agency."""

from typing import Any

from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.submissions.emails import EmailDraft, Sender


def contact_email(contacts: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """The first client contact with an email: (email, first name)."""
    for contact in contacts or []:
        email = (contact.get("email") or "").strip()
        if email:
            name = (contact.get("name") or "").split()
            return email, name[0] if name else None
    return None, None


def _skill_line(row: dict[str, Any]) -> str:
    kind = "must-have" if row["kind"] == "must" else "nice to have"
    if not row["found"]:
        return f"- {row['skill']} ({kind}): not shown on the resume"
    evidence = f" ({row['evidence']})" if row.get("evidence") else ""
    return f"- {row['skill']} ({kind}): yes{evidence}"


def draft(
    candidate: Candidate,
    job: JobOrder,
    writeup: dict[str, Any],
    sender: Sender,
    contacts: list[dict[str, Any]],
) -> EmailDraft:
    to, first_name = contact_email(contacts)
    title = job.title or "the open"
    lines = [f"Hi {first_name}," if first_name else "Hello,", ""]
    lines.append(f"I'd like to submit {candidate.full_name} for the {title} role.")
    fit = [item["text"] for item in writeup.get("fit") or []]
    if fit:
        lines += ["", "Why they fit:", *(f"- {text}" for text in fit)]
    skills = writeup.get("skills") or []
    if skills:
        lines += ["", "Requirements:", *(_skill_line(row) for row in skills)]
    facts = [
        (label, (writeup.get(key) or {}).get("text"))
        for label, key in (
            ("Rate", "rate"),
            ("Availability", "availability"),
            ("Work authorization", "work_auth"),
        )
    ]
    known = [f"{label}: {value}" for label, value in facts if value]
    if known:
        lines += ["", *known]
    screening = writeup.get("screening")
    if screening:
        score = screening.get("score")
        lines += ["", f"Pre-screen: {score}/100" if score is not None else "Pre-screen:"]
        lines += [f"- {line}" for line in screening.get("highlights") or []]
    lines += ["", "The resume is attached.", "", "Thanks,", sender.name, sender.agency_name]
    subject = f"Submittal: {candidate.full_name} for {job.title or 'your open role'}"
    return EmailDraft(to=to, subject=subject[:300], body="\n".join(lines))
