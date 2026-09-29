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
from app.modules.matching.models import JobEmbedding, Match, MatchRun
from app.modules.sources.models import RawPosting, Source, SourceRun
from app.modules.vendors.models import Vendor

__all__ = [
    "Activity",
    "Agency",
    "Candidate",
    "CandidateEmbedding",
    "CandidateImport",
    "CandidateResume",
    "Client",
    "Invite",
    "JobEmbedding",
    "JobIntakeEmail",
    "JobOrder",
    "Match",
    "MatchRun",
    "RawPosting",
    "Source",
    "SourceRun",
    "User",
    "Vendor",
]
