"""Candidate-owned availability answers; no profile or contact details leave this endpoint."""

import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.outreach import compliance
from app.modules.outreach.models import Channel, MessageStatus, OutreachMessage, SuppressionReason
from app.modules.reactivation.models import Change, ChangeSource, ChangeStatus, Recipient, Response
from app.modules.reactivation.schemas import AvailabilityIn, AvailabilityOut


def _ids(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    found = (
        cross_tenant_lookup("lookup_reactivation_link", token)
        if re.fullmatch(r"[0-9a-f]{32}", token)
        else None
    )
    if found is None:
        raise NotFoundError("This availability link is not valid.")
    return found.agency_id, found.recipient_id


def _recipient(db: Session, recipient_id: uuid.UUID) -> Recipient:
    row = db.scalar(select(Recipient).where(Recipient.id == recipient_id).with_for_update())
    message = db.get(OutreachMessage, row.message_id) if row else None
    if (
        row is None
        or message is None
        or message.status
        not in (
            MessageStatus.SENT,
            MessageStatus.DELIVERED,
        )
    ):
        raise NotFoundError("This availability link is not valid.")
    return row


def _view(db: Session, row: Recipient) -> AvailabilityOut:
    agency = db.get(Agency, row.agency_id)
    return AvailabilityOut(
        agency_name=agency.name if agency else "Your recruiter",
        expires_at=row.expires_at,
        response=row.response,
        expired=row.expires_at <= datetime.now(UTC),
    )


def view(token: str) -> AvailabilityOut:
    agency_id, recipient_id = _ids(token)
    with tenant_session(agency_id) as db:
        row = _recipient(db, recipient_id)
        if row.opened_at is None:
            row.opened_at = datetime.now(UTC)
            log_activity(
                db,
                actor=Actor.system(),
                action="reactivation_recipient.opened",
                entity_type="reactivation_recipient",
                entity_id=row.id,
            )
            db.commit()
        return _view(db, row)


def answer(token: str, data: AvailabilityIn) -> AvailabilityOut:
    agency_id, recipient_id = _ids(token)
    with tenant_session(agency_id) as db:
        row = _recipient(db, recipient_id)
        # Stop requests still work after expiry: the page promises them.
        if row.expires_at <= datetime.now(UTC) and data.response is not Response.OPTED_OUT:
            raise ConflictError("This availability link has expired. Contact your recruiter.")
        # A repeated browser POST must not overwrite a recruiter's later profile edits.
        if row.response is not None:
            if row.response is data.response:
                return _view(db, row)
            if data.response is not Response.OPTED_OUT:
                raise ConflictError(
                    "Your answer is already saved. Contact your recruiter to change it."
                )
        candidate = db.scalar(
            select(Candidate).where(Candidate.id == row.candidate_id).with_for_update()
        )
        if candidate is None:
            raise NotFoundError("This availability link is not valid.")
        updates: dict[str, object] = {}
        if data.response is Response.OPEN:
            updates["availability"] = data.availability or "Open to roles"
            if data.rate_expectation is not None:
                updates |= {"rate_expectation": data.rate_expectation, "rate_unit": data.rate_unit}
        elif data.response is Response.NOT_LOOKING:
            updates["availability"] = "Not looking right now"
            row.snoozed_until = datetime.now(UTC) + timedelta(days=90)
        else:
            # The page says stop messages, so revoke both channels and cancel pending sends.
            for channel in Channel:
                addresses = candidate.phones if channel is Channel.SMS else candidate.emails
                for address in addresses:
                    compliance.suppress(
                        db,
                        channel=channel,
                        address=address,
                        reason=SuppressionReason.UNSUBSCRIBE,
                        actor=Actor.system(),
                    )
            candidate.sms_opt_in, candidate.email_opt_out = False, True
        for field, value in updates.items():
            old = getattr(candidate, field)
            if old == value:
                continue
            change = Change(
                id=uuid.uuid4(),
                recipient_id=row.id,
                candidate_id=candidate.id,
                field=field,
                old_value={"value": str(old) if old is not None else None},
                new_value={"value": str(value)},
                source=ChangeSource.LINK,
                status=ChangeStatus.APPLIED,
            )
            db.add(change)
            log_activity(
                db,
                actor=Actor.system(),
                action="reactivation_change.applied",
                entity_type="reactivation_change",
                entity_id=change.id,
                metadata={"candidate_id": candidate.id, "field": field},
            )
            setattr(candidate, field, value)
        if updates:
            candidate.edited_fields = sorted(set(candidate.edited_fields) | updates.keys())
            log_activity(
                db,
                actor=Actor.system(),
                action="candidate.reactivation_updated",
                entity_type="candidate",
                entity_id=candidate.id,
                metadata={"fields": sorted(updates), "recipient_id": row.id},
            )
        row.response, row.responded_at = data.response, datetime.now(UTC)
        log_activity(
            db,
            actor=Actor.system(),
            action="reactivation_recipient.answered",
            entity_type="reactivation_recipient",
            entity_id=row.id,
            metadata={"response": data.response, "candidate_id": candidate.id},
        )
        db.commit()
        return _view(db, row)
