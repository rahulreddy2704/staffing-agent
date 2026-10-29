"""Load demo data: an agency with an owner, an admin and a recruiter, plus a second agency so
tenant isolation can be seen in the browser. Safe to run more than once.

    make seed                                              # Docker
    cd apps/api && uv run python ../../scripts/seed.py     # without Docker

Each agency also gets 200 demo candidates (scripts/seed_candidates.py), 40 of them on the bench
(scripts/seed_bench.py), and 10 job orders with their clients (scripts/seed_jobs.py).
"""

import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
# Seeding parses and imports inline, not through a worker.
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
# The demo has client job orders, so its agencies start with Recruitment on (real signups don't).
os.environ.setdefault("NEW_AGENCY_RECRUITMENT_ENABLED", "true")

from seed_bench import seed_bench  # noqa: E402
from seed_candidates import seed_candidates  # noqa: E402
from seed_jobs import seed_jobs, seed_matching  # noqa: E402
from seed_requirements import seed_requirements  # noqa: E402

from app import models  # noqa: E402,F401
from app.core.config import get_settings  # noqa: E402
from app.core.security import Role, hash_password  # noqa: E402
from app.core.tenancy import tenant_session  # noqa: E402
from app.events.activity import log_activity  # noqa: E402
from app.events.actor import Actor  # noqa: E402
from app.modules.auth import service  # noqa: E402
from app.modules.auth.models import User  # noqa: E402
from app.modules.auth.schemas import SignupIn  # noqa: E402

DEMO_PASSWORD = "staffpilot-demo"  # development data only

AGENCIES = [
    {
        "name": "Demo Staffing",
        "owner": ("Olivia Owner", "owner@demo.staffpilot.dev"),
        "team": [
            ("Avery Admin", "admin@demo.staffpilot.dev", Role.ADMIN),
            ("Riley Recruiter", "recruiter@demo.staffpilot.dev", Role.RECRUITER),
        ],
    },
    {
        "name": "Rival Recruiting",
        "owner": ("Rowan Rival", "owner@rival.staffpilot.dev"),
        "team": [],
    },
]


def main() -> None:
    settings = get_settings()
    if settings.environment == "production":
        sys.exit("Refusing to seed demo accounts with a known password into production.")
    signup_code = settings.signup_code.get_secret_value() if settings.signup_code else None
    for spec in AGENCIES:
        owner_name, owner_email = spec["owner"]
        found = service.find_login(owner_email)
        if found is not None:
            count = seed_candidates(found.agency_id, found.user_id)
            bench = seed_bench(found.agency_id, found.user_id)
            jobs = seed_jobs(found.agency_id, found.user_id)
            seed_requirements(found.agency_id, found.user_id)
            seed_matching(found.agency_id, found.user_id)
            print(
                f"= {spec['name']} already exists ({count} candidates, {bench} on the bench,",
                end="",
            )
            print(f" {jobs} jobs)")
            continue
        session = service.signup(
            SignupIn(
                agency_name=spec["name"],
                name=owner_name,
                email=owner_email,
                password=DEMO_PASSWORD,
                signup_code=signup_code,
            )
        )
        with tenant_session(session.agency.id) as db:
            for name, email, role in spec["team"]:
                user = User(
                    id=uuid.uuid4(),
                    email=email,
                    name=name,
                    password_hash=hash_password(DEMO_PASSWORD),
                    role=role,
                )
                db.add(user)
                log_activity(
                    db,
                    actor=Actor.user(session.user.id),
                    action="user.created",
                    entity_type="user",
                    entity_id=user.id,
                    metadata={"email": email, "role": role, "via": "seed"},
                )
            db.commit()
        count = seed_candidates(session.agency.id, session.user.id)
        bench = seed_bench(session.agency.id, session.user.id)
        jobs = seed_jobs(session.agency.id, session.user.id)
        seed_requirements(session.agency.id, session.user.id)
        people = f"{len(spec['team'])} teammates, {count} candidates"
        print(f"+ {spec['name']}: {owner_email}, {people}, {bench} on the bench, {jobs} jobs")
    print(f"Every demo account uses the password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
