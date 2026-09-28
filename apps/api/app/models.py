"""Imports every model so SQLAlchemy's metadata (Alembic, tests) knows all tables.

Add each new module's models here.
"""

from app.events.models import Activity
from app.modules.auth.models import Agency, Invite, User
from app.modules.candidates.models import (
    Candidate,
    CandidateEmbedding,
    CandidateImport,
    CandidateResume,
)
from app.modules.clients.models import Client
from app.modules.jobs.models import JobIntakeEmail, JobOrder

__all__ = [
    "Activity",
    "Agency",
    "Candidate",
    "CandidateEmbedding",
    "CandidateImport",
    "CandidateResume",
    "Client",
    "Invite",
    "JobIntakeEmail",
    "JobOrder",
    "User",
]
