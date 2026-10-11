"""Imports every model so SQLAlchemy's metadata (Alembic, tests) knows all tables.

Add each new module's models here.
"""

from app.events.models import Activity
from app.modules.ats.models import AtsConnection, AtsExternalLink, AtsRun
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
from app.modules.nudges.models import FollowUp, NudgeRule, NudgeStep, Placement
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
from app.modules.sources.models import RawPosting, Source, SourceRun
from app.modules.submissions.models import Submission, SubmissionEmail
from app.modules.submittals.models import SubmittalPack
from app.modules.vendors.models import Vendor
from app.modules.billing.models import BillingAccount, BillingEvent, UsageCounter

__all__ = [
    "Activity",
    "Agency",
    "AgencySmsNumber",
<<<<<<< HEAD
    "BillingAccount",
    "BillingEvent",
=======
    "AtsConnection",
    "AtsExternalLink",
    "AtsRun",
>>>>>>> worktree-agent-a1fe4d302aa2360f7
    "Candidate",
    "CandidateEmbedding",
    "CandidateImport",
    "CandidateResume",
    "Client",
    "ContactSuppression",
    "ExtensionToken",
    "FollowUp",
    "HotlistItem",
    "HotlistRun",
    "Invite",
    "JobEmbedding",
    "JobIntakeEmail",
    "JobOrder",
    "Match",
    "MatchRun",
    "MessageTemplate",
    "NudgeRule",
    "NudgeStep",
    "OutreachBatch",
    "OutreachMessage",
    "OutreachThread",
    "Placement",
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
    "UsageCounter",
    "Vendor",
    "Verification",
]
