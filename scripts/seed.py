"""Load demo data: an agency with an owner, an admin and a recruiter, plus a second agency so
tenant isolation can be seen in the browser. Safe to run more than once.

    make seed                                              # Docker
    cd apps/api && uv run python ../../scripts/seed.py     # without Docker

Candidates (C1) and job orders (C2) get added here as those components land.
"""

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

from app import models  # noqa: E402,F401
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


def _already_seeded(email: str) -> bool:
    return service.find_login(email) is not None


def main() -> None:
    for spec in AGENCIES:
        owner_name, owner_email = spec["owner"]
        if _already_seeded(owner_email):
            print(f"= {spec['name']} already exists")
            continue
        session = service.signup(
            SignupIn(
                agency_name=spec["name"],
                name=owner_name,
                email=owner_email,
                password=DEMO_PASSWORD,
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
        print(f"+ {spec['name']}: {owner_email} and {len(spec['team'])} teammates")
    print(f"Every demo account uses the password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
