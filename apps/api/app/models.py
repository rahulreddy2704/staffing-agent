"""Imports every model so SQLAlchemy's metadata (Alembic, tests) knows all tables.

Add each new module's models here.
"""

from app.ai.models import AiCall
from app.events.models import Activity
from app.modules.ats.models import AtsConnection, AtsExternalLink, AtsRun
from app.modules.auth.models import Agency, Invite, PasswordReset, User
from app.modules.billing.models import BillingAccount, BillingEvent, UsageCounter
from app.modules.candidates.models import (
    Candidate,
    CandidateEmbedding,
    CandidateImport,
    CandidateResume,
)
from app.modules.clients.models import Client
from app.modules.confirmations.models import ConsultantConfirmation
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
from app.modules.reactivation.models import Campaign as ReactivationCampaign
from app.modules.reactivation.models import Change as ReactivationChange
from app.modules.reactivation.models import Recipient as ReactivationRecipient
from app.modules.requirements.models import GateDecision
from app.modules.scheduling.models import (
    CalendarConnection,
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewSlot,
)
from app.modules.sources.models import RawPosting, Source, SourceDailyStats, SourceRun
from app.modules.submissions.models import Submission, SubmissionEmail
from app.modules.submittals.models import SubmittalPack
from app.modules.vendor_contacts.models import VendorContact
from app.modules.vendors.models import Vendor

__all__ = [
    "Activity",
    "AiCall",
    "Agency",
    "AgencySmsNumber",
    "BillingAccount",
    "BillingEvent",
    "AtsConnection",
    "AtsExternalLink",
    "AtsRun",
    "CalendarConnection",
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
    "NudgeRule",
    "NudgeStep",
    "OutreachBatch",
    "OutreachMessage",
    "OutreachThread",
    "Placement",
    "PasswordReset",
    "ReactivationCampaign",
    "ReactivationChange",
    "ReactivationRecipient",
    "Prescreen",
    "PrescreenTurn",
    "GateDecision",
    "RawPosting",
    "SourceDailyStats",
    "RtrConfirmation",
    "Source",
    "SourceRun",
    "Submission",
    "SubmissionEmail",
    "SubmittalPack",
    "VendorContact",
    "ConsultantConfirmation",
    "TailoredResume",
    "User",
    "UserMailbox",
    "UsageCounter",
    "Vendor",
    "Verification",
]
