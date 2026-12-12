import uuid
from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import RedirectResponse

from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.auth.access import recruitment_only
from app.modules.scheduling import booking, connections, needs, offers, service
from app.modules.scheduling.models import CalendarProviderName, InterviewStatus
from app.modules.scheduling.schemas import (
    CalendarStatusOut,
    CancelIn,
    ConnectIn,
    ConnectionOut,
    ConnectOut,
    InterviewDetailOut,
    InterviewListOut,
    InterviewView,
    NeedsSchedulingListOut,
    OfferIn,
    OfferOut,
    OtherTimesIn,
    OutcomeIn,
    ParsedSlotsOut,
    ParseSlotsIn,
    PickIn,
    PublicCancelIn,
    PublicOut,
    RescheduleIn,
    SchedulingSettingsIn,
    SchedulingSettingsOut,
    StatsOut,
)

router = APIRouter(tags=["scheduling"])


# --- Settings -> Calendar -------------------------------------------------------------------


@router.get("/calendar", dependencies=[recruitment_only])
def get_calendar(tenant: Tenant) -> CalendarStatusOut:
    current = connections.status(tenant)
    return CalendarStatusOut(
        configured=current.configured,
        connection=ConnectionOut.model_validate(current.connection) if current.connection else None,
        default_timezone=service.settings_view(tenant).default_timezone,
    )


@router.post("/calendar/connect", dependencies=[recruitment_only])
def connect_calendar(data: ConnectIn, tenant: Tenant) -> ConnectOut:
    """The provider's sign-in page for this user; the provider sends them back to the callback."""
    return ConnectOut(authorization_url=connections.connect(tenant, data.provider))


@router.get("/calendar/callback/{provider}", dependencies=[recruitment_only])
def calendar_callback(
    provider: CalendarProviderName,
    tenant: Tenant,
    code: Annotated[str | None, Query(max_length=2000)] = None,
    state: Annotated[str | None, Query(max_length=2000)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    """Where Google or Microsoft sends the browser after sign-in. Always ends on the settings
    page, with `connected` or `error` in the address."""
    back = f"{get_settings().web_app_url.rstrip('/')}/settings/calendar"
    try:
        if error or not code or not state:
            raise DomainError(
                "Calendar access wasn't granted."
                if error
                else "The calendar sign-in was incomplete."
            )
        connections.complete(tenant, provider, code, state)
    except DomainError as exc:
        return RedirectResponse(f"{back}?error={quote(exc.message)}", status_code=302)
    return RedirectResponse(f"{back}?connected={provider.value}", status_code=302)


@router.delete(
    "/calendar/connection", status_code=status.HTTP_204_NO_CONTENT, dependencies=[recruitment_only]
)
def disconnect_calendar(tenant: Tenant) -> Response:
    connections.disconnect(tenant)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/scheduling/settings", dependencies=[recruitment_only])
def get_scheduling_settings(tenant: Tenant) -> SchedulingSettingsOut:
    return service.settings_view(tenant)


@router.patch("/scheduling/settings", dependencies=[recruitment_only])
def update_scheduling_settings(
    data: SchedulingSettingsIn, tenant: TenantAdmin
) -> SchedulingSettingsOut:
    return service.update_settings(tenant, data)


# --- Offers: the client's times and the candidate's link -------------------------------------


@router.post(
    "/interview-offers", status_code=status.HTTP_201_CREATED, dependencies=[recruitment_only]
)
def create_offer(data: OfferIn, tenant: Tenant) -> OfferOut:
    """Offer the client's times to the candidate: the link goes out through outreach."""
    offer = offers.create(tenant, data)
    return service.offer_out(tenant.db, offer)


@router.post("/interview-offers/parse-slots", dependencies=[recruitment_only])
def parse_slots(data: ParseSlotsIn, tenant: Tenant) -> ParsedSlotsOut:
    return service.parse_slots(tenant, data)


@router.get("/interview-offers", dependencies=[recruitment_only])
def list_offers(submission_id: uuid.UUID, tenant: Tenant) -> list[OfferOut]:
    return service.offers_for_submission(tenant, submission_id)


@router.get("/interview-offers/{offer_id}", dependencies=[recruitment_only])
def get_offer(offer_id: uuid.UUID, tenant: Tenant) -> OfferOut:
    return service.offer_detail(tenant, offer_id)


@router.post("/interview-offers/{offer_id}/resend", dependencies=[recruitment_only])
def resend_offer(offer_id: uuid.UUID, tenant: Tenant) -> OfferOut:
    return service.offer_out(tenant.db, offers.resend(tenant, offer_id))


@router.post("/interview-offers/{offer_id}/cancel", dependencies=[recruitment_only])
def cancel_offer(offer_id: uuid.UUID, tenant: Tenant) -> OfferOut:
    return service.offer_out(tenant.db, offers.cancel(tenant, offer_id))


# --- Interviews -------------------------------------------------------------------------------


@router.get("/interviews", dependencies=[recruitment_only])
def list_interviews(
    tenant: Tenant,
    view: InterviewView = "upcoming",
    recruiter_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
    status: InterviewStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InterviewListOut:
    items, total, counts = service.list_interviews(
        tenant,
        view,
        recruiter_id=recruiter_id,
        job_id=job_id,
        candidate_id=candidate_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return InterviewListOut(items=items, total=total, counts=counts)


@router.get("/interviews/needs-scheduling", dependencies=[recruitment_only])
def needs_scheduling(
    tenant: Tenant,
    recruiter_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
) -> NeedsSchedulingListOut:
    return NeedsSchedulingListOut(
        items=needs.needs_scheduling(
            tenant, recruiter_id=recruiter_id, job_id=job_id, candidate_id=candidate_id
        )
    )


@router.get("/interviews/stats", dependencies=[recruitment_only])
def interview_stats(tenant: Tenant, days: Annotated[int, Query(ge=7, le=365)] = 90) -> StatsOut:
    """Interviews by recruiter and outcome, and the candidates flagged for ghosting."""
    return service.stats_view(tenant, days)


@router.get("/interviews/{interview_id}", dependencies=[recruitment_only])
def get_interview(interview_id: uuid.UUID, tenant: Tenant) -> InterviewDetailOut:
    return service.interview_detail(tenant, interview_id)


@router.post("/interviews/{interview_id}/reschedule", dependencies=[recruitment_only])
def reschedule_interview(
    interview_id: uuid.UUID, data: RescheduleIn, tenant: Tenant
) -> InterviewDetailOut:
    service.reschedule(tenant, interview_id, data)
    return service.interview_detail(tenant, interview_id)


@router.post("/interviews/{interview_id}/cancel", dependencies=[recruitment_only])
def cancel_interview(interview_id: uuid.UUID, data: CancelIn, tenant: Tenant) -> InterviewDetailOut:
    service.cancel(tenant, interview_id, data.reason, data.reoffer)
    return service.interview_detail(tenant, interview_id)


@router.post("/interviews/{interview_id}/outcome", dependencies=[recruitment_only])
def record_outcome(interview_id: uuid.UUID, data: OutcomeIn, tenant: Tenant) -> InterviewDetailOut:
    service.record_outcome(tenant, interview_id, data.outcome)
    return service.interview_detail(tenant, interview_id)


# --- The candidate's page (public; the 128-bit token is the key) -------------------------------


@router.get("/schedule/{token}", tags=["public"])
def get_schedule(token: str) -> PublicOut:
    return booking.view(token)


@router.post("/schedule/{token}/book", tags=["public"])
def book_time(token: str, data: PickIn) -> PublicOut:
    """First come, first served: a time someone else just took answers 409."""
    return booking.book(token, data.slot_id)


@router.post("/schedule/{token}/reschedule", tags=["public"])
def reschedule_time(token: str, data: PickIn) -> PublicOut:
    return booking.reschedule(token, data.slot_id)


@router.post("/schedule/{token}/cancel", tags=["public"])
def cancel_time(token: str, data: PublicCancelIn) -> PublicOut:
    return booking.cancel(token, data.reason)


@router.post("/schedule/{token}/other-times", tags=["public"])
def ask_for_other_times(token: str, data: OtherTimesIn) -> PublicOut:
    return booking.other_times(token, data.note)


@router.get("/schedule/{token}/calendar.ics", tags=["public"])
def download_calendar_file(token: str) -> Response:
    filename, content = booking.calendar_file(token)
    return Response(
        content,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
