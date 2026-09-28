"""Demo candidates for scripts/seed.py: 200 per agency, through the real pipeline.

- 50 resumes from apps/api/tests/fixtures/resumes go through upload, text extraction,
  grounding and duplicate detection. Instead of Claude, a stand-in "parses" each file into its
  ground truth, so seeding is free, offline and repeatable.
- 150 more come from a generated CSV, imported with the normal column mapping.

Tasks run inline (CELERY_TASK_ALWAYS_EAGER, set by seed.py before the app loads).
"""

import io
import itertools
import json
import random
import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.ai.llm import LLMResult, LLMUsage
from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.modules.candidates import imports, parsing, resumes
from app.modules.candidates.models import Candidate
from app.modules.candidates.parsing import (
    ParsedCertification,
    ParsedEducation,
    ParsedJob,
    ParsedLocation,
    ParsedResume,
)
from app.modules.candidates.resumes import UploadedFile

# The repo layout, or the api container's (/app) when run with `make seed`.
FIXTURES = next(
    path
    for path in (
        Path(__file__).resolve().parents[1] / "apps" / "api" / "tests" / "fixtures" / "resumes",
        Path("/app/tests/fixtures/resumes"),
    )
    if path.exists()
)
CSV_ROWS = 150

FIRST = [
    "Alex",
    "Jordan",
    "Taylor",
    "Morgan",
    "Casey",
    "Riley",
    "Avery",
    "Quinn",
    "Parker",
    "Reese",
    "Dakota",
    "Skyler",
    "Cameron",
    "Drew",
    "Hayden",
    "Jamie",
    "Kendall",
    "Logan",
    "Peyton",
    "Rowan",
    "Sasha",
    "Tatum",
    "Elena",
    "Mateo",
    "Noor",
    "Kenji",
    "Amara",
    "Dev",
    "Ingrid",
    "Tariq",
]
LAST = [
    "Anderson",
    "Bennett",
    "Chavez",
    "Dang",
    "Ellis",
    "Foster",
    "Gupta",
    "Hughes",
    "Ibarra",
    "Jovanovic",
    "Khan",
    "Larsen",
    "Moreno",
    "Nakamura",
    "Okoye",
    "Price",
    "Quintero",
    "Reddy",
    "Schwartz",
    "Thompson",
    "Usman",
    "Vasquez",
    "Whitaker",
    "Xu",
    "Young",
    "Zimmerman",
]
CITIES = [
    ("Austin", "TX"),
    ("Dallas", "TX"),
    ("Houston", "TX"),
    ("Phoenix", "AZ"),
    ("Denver", "CO"),
    ("Chicago", "IL"),
    ("Atlanta", "GA"),
    ("Charlotte", "NC"),
    ("Columbus", "OH"),
    ("Nashville", "TN"),
    ("Seattle", "WA"),
    ("Tampa", "FL"),
    ("Newark", "NJ"),
    ("Minneapolis", "MN"),
    ("Salt Lake City", "UT"),
]
ROLES = {
    "Software Engineer": ["Python", "Java", "AWS", "SQL", "React", "Docker", "Kubernetes", "Go"],
    "Data Analyst": ["SQL", "Excel", "Tableau", "Power BI", "Python", "Statistics"],
    "Registered Nurse": ["BLS", "ACLS", "Epic", "Telemetry", "Patient Care", "IV Therapy"],
    "Medical Assistant": ["Vital Signs", "Phlebotomy", "EHR", "Scheduling", "CPR"],
    "Forklift Operator": ["Forklift", "Pallet Jack", "OSHA 10", "RF Scanning", "Inventory"],
    "CNC Machinist": ["CNC Programming", "G-Code", "Blueprint Reading", "Mastercam", "Calipers"],
    "Accounts Payable Clerk": ["QuickBooks", "Invoicing", "Excel", "SAP", "Reconciliation"],
    "Customer Service Representative": [
        "Zendesk",
        "Salesforce",
        "Call Center",
        "Bilingual Spanish",
    ],
    "Project Manager": ["Agile", "Scrum", "Jira", "PMP", "Budgeting", "Stakeholder Management"],
    "Electrical Engineer": ["AutoCAD", "PLC", "Circuit Design", "MATLAB", "NEC Code"],
}
AUTHS = ["US Citizen", "US Citizen", "US Citizen", "Green Card", "H-1B", "GC EAD", "", "", ""]
STATUSES = ["Active"] * 8 + ["Placed", "Inactive"]
SOURCES = ["Indeed", "LinkedIn", "Referral", "Dice", "Monster", "Job fair", "Website"]


class GroundTruthParser:
    """Stands in for LLMClient: returns the fixture's ground truth for the resume it's given."""

    model = "seed-ground-truth"

    def __init__(self, truths: list[dict[str, Any]]) -> None:
        self._truths = truths

    def structured(self, schema: type, messages: str, **options: Any) -> LLMResult:
        text = messages.lower()
        truth = next(t for t in self._truths if t["emails"][0].lower() in text)
        return LLMResult(to_parsed(truth, messages), self.model, LLMUsage(0, 0), 0, None)


_AUTH_LINE = re.compile(r"^.*(authoriz|visa|citizen|green card|\bead\b|\btn\b).*$", re.I | re.M)


def to_parsed(truth: dict[str, Any], text: str) -> ParsedResume:
    # Grounding keeps work authorization only with the resume's own words for it.
    statement = _AUTH_LINE.search(text) if truth["work_authorization"] else None
    return ParsedResume(
        full_name=truth["full_name"],
        emails=truth["emails"],
        phones=[f"({p[2:5]}) {p[5:8]}-{p[8:]}" for p in truth["phones"]],
        linkedin_url=truth["linkedin_url"],
        current_title=truth["title"],
        summary=None,
        location=ParsedLocation(city=truth["city"], state=truth["state"], country=truth["country"]),
        work_authorization=truth["work_authorization"] if statement else None,
        work_authorization_statement=statement.group(0).strip() if statement else None,
        stated_years_experience=None,
        skills=truth["skills"],
        work_history=[
            ParsedJob(
                title=j["title"],
                company=j["company"],
                location=None,
                start_date=j["start"],
                end_date=j["end"],
                is_current=j["end"] is None,
            )
            for j in truth["work_history"]
        ],
        education=[ParsedEducation(**e) for e in truth["education"]],
        certifications=[ParsedCertification(**c) for c in truth["certifications"]],
    )


def demo_csv(seed: int = 20260927) -> str:
    rng = random.Random(seed)
    # Distinct names and phones, so duplicate detection keeps every demo person separate.
    names = list(itertools.product(FIRST, LAST))
    rng.shuffle(names)
    buffer = io.StringIO()
    buffer.write("First Name,Last Name,Email,Phone,Title,City,State,Skills,Work Authorization,"
                 "Status,Source,Last Contacted,Desired Rate\n")  # fmt: skip
    for i in range(CSV_ROWS):
        first, last = names[i]
        city, state = rng.choice(CITIES)
        title = rng.choice(list(ROLES))
        skills = "; ".join(rng.sample(ROLES[title], k=min(len(ROLES[title]), rng.randint(3, 6))))
        contacted = (
            "" if rng.random() < 0.4 else f"{rng.randint(1, 12):02d}/{rng.randint(1, 28):02d}/2026"
        )
        rate = f"${rng.randint(18, 95)}/hr" if rng.random() < 0.6 else ""
        email = f"{first.lower()}.{last.lower()}{i}@example.com"
        phone = f"({('214', '512')[i // 100]}) 555-01{i % 100:02d}"
        buffer.write(
            f'{first},{last},{email},{phone},{title},{city},{state},"{skills}",{rng.choice(AUTHS)},'
            f"{rng.choice(STATUSES)},{rng.choice(SOURCES)},{contacted},{rate}\n"
        )
    return buffer.getvalue()


def seed_candidates(agency_id: uuid.UUID, owner_id: uuid.UUID) -> int:
    """Add demo candidates unless the agency already has some. Returns how many exist after."""
    with tenant_session(agency_id) as db:
        existing = db.scalar(select(func.count()).select_from(Candidate)) or 0
        if existing:
            return existing
        tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)

        truths = json.loads((FIXTURES / "ground_truth.json").read_text(encoding="utf-8"))
        parsing.get_llm = lambda: GroundTruthParser(truths)  # type: ignore[assignment]
        files = [UploadedFile(t["file"], (FIXTURES / t["file"]).read_bytes()) for t in truths]
        import_id = None
        for start in range(0, len(files), resumes.MAX_FILES_PER_REQUEST):
            result = resumes.upload_resumes(tenant, files[start : start + 25], import_id)
            import_id = result.candidate_import.id if result.candidate_import else import_id

        csv_import = imports.preview_csv(tenant, "demo-ats-export.csv", demo_csv().encode())
        imports.start_csv_import(tenant, csv_import.id, csv_import.preview["suggested_mapping"])
        return db.scalar(select(func.count()).select_from(Candidate)) or 0
