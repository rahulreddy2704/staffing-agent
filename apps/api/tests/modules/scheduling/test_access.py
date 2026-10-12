"""Who may reach scheduling: the Recruitment switch, the bench_sales role, and other agencies."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.tenancy import tenant_session
from app.modules.scheduling.models import (
    CalendarConnection,
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewSlot,
)
from tests.modules.scheduling.flows import book_first
from tests.modules.scheduling.helpers import (
    at,
    candidate_phone,
    create_offer,
    link_token,
    page,
    sent_submittal,
)
from tests.support import API, invite_and_accept, signup

GATED = [
    ("get", "/calendar", {}),
    ("post", "/calendar/connect", {"json": {"provider": "google"}}),
    ("get", "/calendar/callback/google", {}),
    ("delete", "/calendar/connection", {}),
    ("get", "/scheduling/settings", {}),
    ("post", "/interview-offers", {"json": {}}),
    ("post", "/interview-offers/parse-slots", {"json": {"text": "Oct 14 2pm"}}),
    ("get", f"/interview-offers?submission_id={uuid.uuid4()}", {}),
    ("get", f"/interview-offers/{uuid.uuid4()}", {}),
    ("post", f"/interview-offers/{uuid.uuid4()}/resend", {}),
    ("post", f"/interview-offers/{uuid.uuid4()}/cancel", {}),
    ("get", "/interviews", {}),
    ("get", "/interviews/needs-scheduling", {}),
    ("get", "/interviews/stats", {}),
    ("get", f"/interviews/{uuid.uuid4()}", {}),
    ("post", f"/interviews/{uuid.uuid4()}/reschedule", {"json": {}}),
    ("post", f"/interviews/{uuid.uuid4()}/cancel", {"json": {}}),
    ("post", f"/interviews/{uuid.uuid4()}/outcome", {"json": {"outcome": "completed"}}),
]


def test_a_bench_sales_user_is_refused_everywhere_in_scheduling(client, owner):
    bench = invite_and_accept(client, owner, role="bench_sales", name="Bea Bench")

    for method, path, options in GATED:
        response = client.request(method, f"{API}{path}", headers=bench.headers, **options)
        assert response.status_code == 403, (method, path, response.status_code)
        assert response.json()["detail"] == "Your role can't use the recruiting features."


def test_everything_is_refused_while_recruitment_is_off_but_candidates_keep_their_links(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    made = book_first(
        client, owner, sent, admin_engine, [at(scheduling_clock, 3), at(scheduling_clock, 4)]
    )
    client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": False}, headers=owner.headers
    )

    for method, path, options in GATED:
        response = client.request(method, f"{API}{path}", headers=owner.headers, **options)
        assert response.status_code == 403, (method, path, response.status_code)
        assert response.json()["detail"] == "Recruitment is turned off for this agency."
    # A candidate with a link can still see it, move it or cancel it: they were sent it.
    assert page(client, made.token)["status"] == "booked"
    assert client.post(f"{API}/schedule/{made.token}/cancel", json={}).status_code == 200


def test_a_calendar_can_be_connected_by_any_recruiter_but_only_admins_change_settings(
    client, owner
):
    recruiter = invite_and_accept(client, owner)

    assert client.get(f"{API}/calendar", headers=recruiter.headers).status_code == 200
    assert client.get(f"{API}/scheduling/settings", headers=recruiter.headers).status_code == 200
    response = client.patch(
        f"{API}/scheduling/settings", json={"link_days": 3}, headers=recruiter.headers
    )
    assert response.status_code == 403


# --- another agency ------------------------------------


@pytest.fixture
def two_agencies(client, sent, calendar, scheduling_clock, admin_engine):
    a = signup(client, agency_name="Agency A", name="Alice A")
    made = book_first(
        client, a, sent, admin_engine, [at(scheduling_clock, 3), at(scheduling_clock, 4)]
    )
    offer_id = made.offer["id"]
    b = signup(client, agency_name="Agency B", name="Bob B")
    return a, b, made, offer_id


def test_another_agency_cannot_see_or_change_an_agencys_interviews_and_offers(client, two_agencies):
    a, b, made, offer_id = two_agencies
    interview_id = made.interview_id

    for method, path, options in [
        ("get", f"/interviews/{interview_id}", {}),
        (
            "post",
            f"/interviews/{interview_id}/reschedule",
            {"json": {"starts_at": "2030-01-01T10:00"}},
        ),
        ("post", f"/interviews/{interview_id}/cancel", {"json": {}}),
        ("post", f"/interviews/{interview_id}/outcome", {"json": {"outcome": "completed"}}),
        ("get", f"/interview-offers/{offer_id}", {}),
        ("post", f"/interview-offers/{offer_id}/resend", {}),
        ("post", f"/interview-offers/{offer_id}/cancel", {}),
        ("get", f"/interview-offers?submission_id={made.sent.submission_id}", {}),
    ]:
        response = client.request(method, f"{API}{path}", headers=b.headers, **options)
        assert response.status_code == 404, (method, path, response.status_code)

    listing = client.get(f"{API}/interviews", headers=b.headers).json()
    assert listing["items"] == [] and listing["counts"] == {
        "upcoming": 0,
        "needs_scheduling": 0,
        "past": 0,
    }
    assert (
        client.get(f"{API}/interviews", params={"view": "past"}, headers=b.headers).json()["items"]
        == []
    )
    assert client.get(f"{API}/interviews/needs-scheduling", headers=b.headers).json()["items"] == []
    stats = client.get(f"{API}/interviews/stats", headers=b.headers).json()
    assert stats["recruiters"] == [] and stats["ghosting"] == []
    assert (
        client.get(
            f"{API}/interviews", params={"job_id": made.sent.job_id}, headers=b.headers
        ).json()["items"]
        == []
    )
    # The owner's own view is untouched.
    assert client.get(f"{API}/interviews/{interview_id}", headers=a.headers).status_code == 200


def test_another_agency_cannot_offer_times_on_a_submission_it_does_not_own(
    client, two_agencies, scheduling_clock
):
    _, b, made, _ = two_agencies

    refused = create_offer(
        client, b, made.sent.submission_id, [at(scheduling_clock, 5)], expect=404
    )

    assert refused["detail"] == "Submission not found."


def test_no_response_contains_another_agencys_ids(client, two_agencies, admin_engine):
    a, b, made, offer_id = two_agencies
    with admin_engine.connect() as conn:
        a_ids = {made.interview_id, offer_id, a.agency_id, *made.slot_ids}
        for table in ("interview_notices", "interview_slots"):
            a_ids |= {str(r.id) for r in conn.execute(text(f"SELECT id FROM {table}"))}
    assert len(a_ids) > 8

    for path in (
        "/interviews",
        "/interviews?view=past",
        "/interviews/needs-scheduling",
        "/interviews/stats",
        "/calendar",
    ):
        response = client.get(f"{API}{path}", headers=b.headers)
        assert response.status_code == 200, path
        assert [i for i in a_ids if i in response.text] == [], path


def test_the_database_hides_the_scheduling_tables_from_other_agencies(two_agencies):
    a, b, _, _ = two_agencies
    tables = (
        "calendar_connections",
        "interview_offers",
        "interview_slots",
        "interviews",
        "interview_notices",
    )

    with tenant_session(uuid.UUID(b.agency_id)) as db:
        for table in tables:
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
            assert (
                db.execute(
                    text(f"SELECT count(*) FROM {table} WHERE agency_id = :a"), {"a": a.agency_id}
                ).scalar()
                == 0
            )
        for model in (
            CalendarConnection,
            InterviewOffer,
            InterviewSlot,
            Interview,
            InterviewNotice,
        ):
            assert db.query(model).count() == 0
    with tenant_session(uuid.UUID(a.agency_id)) as db:
        assert db.query(Interview).count() == 1 and db.query(InterviewSlot).count() == 2


def test_a_row_cannot_point_into_another_agency(two_agencies, admin_engine):
    """Same-agency foreign keys: an interview of agency B can't reference A's submission."""
    a, b, made, offer_id = two_agencies
    with pytest.raises(IntegrityError), admin_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO interview_offers (id, agency_id, submission_id, job_id, candidate_id,"
                " status, expires_at, interview_type, duration_minutes, timezone)"
                " VALUES (gen_random_uuid(), :b, :s, :j, :c, 'open', now() + interval '1 day',"
                " 'phone', 30, 'UTC')"
            ),
            {
                "b": b.agency_id,
                "s": made.sent.submission_id,
                "j": made.sent.job_id,
                "c": made.sent.candidate_id,
            },
        )


def test_a_token_finds_only_its_own_agencys_offer(
    client, two_agencies, sent, scheduling_clock, admin_engine
):
    _, b, made, _ = two_agencies
    other = sent_submittal(client, b, name="Bea Booker", sms_number="+15125550177")
    create_offer(client, b, other.submission_id, [at(scheduling_clock, 5)])

    token_b = link_token(sent, candidate_phone(admin_engine, other.candidate_id))

    assert page(client, made.token)["agency_name"] == "Agency A"
    assert page(client, token_b)["agency_name"] == "Agency B"
