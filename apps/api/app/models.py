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
from app.modules.extension.models import ExtensionToken
from app.modules.hotlists.models import HotlistItem, HotlistRun
from app.modules.jobs.models import JobIntakeEmail, JobOrder
from app.modules.mailboxes.models import UserMailbox
from app.modules.matching.models import JobEmbedding, Match, MatchRun
from app.modules.outreach.models import (
    AgencySmsNumber,
    ContactSuppression,
    MessageTemplate,
    OutreachBatch,
    OutreachMessage,
    OutreachThread,
)
from app.modules.preparation.models import RtrConfirmation, TailoredResume, Verification
from app.modules.prescreen.models import Prescreen, PrescreenTurn
from app.modules.scheduling.models import (
    CalendarConnection,
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewSlot,
)
from app.modules.sources.models import RawPosting, Source, SourceRun
from app.modules.submissions.models import Submission, SubmissionEmail
from app.modules.submittals.models import SubmittalPack
from app.modules.vendors.models import Vendor

__all__ = [
    "Activity",
    "Agency",
    "AgencySmsNumber",
    "CalendarConnection",
    "Candidate",
    "CandidateEmbedding",
    "CandidateImport",
    "CandidateResume",
    "Client",
    "ContactSuppression",
    "ExtensionToken",
    "HotlistItem",
    "HotlistRun",
    "Interview",
    "InterviewNotice",
    "InterviewOffer",
    "InterviewSlot",
    "Invite",
    "JobEmbedding",
    "JobIntakeEmail",
    "JobOrder",
    "Match",
    "MatchRun",
    "MessageTemplate",
    "OutreachBatch",
    "OutreachMessage",
    "OutreachThread",
    "Prescreen",
    "PrescreenTurn",
    "RawPosting",
    "RtrConfirmation",
    "Source",
    "SourceRun",
    "Submission",
    "SubmissionEmail",
    "SubmittalPack",
    "TailoredResume",
    "User",
    "UserMailbox",
    "Vendor",
    "Verification",
]
