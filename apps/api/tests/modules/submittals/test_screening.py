"""The pre-screen (C5) reaches the submittal: score and highlights for the client, red flags
only for the approver, availability and work authorization from the candidate's answers."""

import uuid

from tests.modules.matching.helpers import active_job
from tests.modules.outreach.conftest import clock, sent, sms_webhook  # noqa: F401
from tests.modules.outreach.helpers import candidates, contact, phone_of, ready, text_in
from tests.modules.preparation.helpers import WORK_HISTORY
from tests.modules.prescreen.conftest import prescreen_clock  # noqa: F401
from tests.modules.prescreen.test_flow import STRONG, _say, _token
from tests.modules.submittals.helpers import RESUME_WITH_CONTACTS, client_company, make
from tests.support import signup


def test_a_finished_screen_becomes_the_packs_screening_highlights(
    client,
    sent,  # noqa: F811
    admin_engine,
):
    owner = signup(client)
    ready(client, owner)
    (candidate_id,) = candidates(
        owner, 1, resume_text=RESUME_WITH_CONTACTS, work_history=WORK_HISTORY
    )
    company = client_company(client, owner)
    job = active_job(client, owner, client_id=company["id"])
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "Yes I'm interested", sid=f"SM-{uuid.uuid4().hex[:12]}")
    token = _token(sent, phone)
    for answer in STRONG:
        _say(client, token, answer)

    pack = make(client, owner, job["id"], candidate_id)

    screening = pack["writeup"]["screening"]
    assert screening["score"] == 100 and screening["red_flags"] == []
    assert screening["highlights"] == [
        "Interested; can start in about 2 weeks.",
        "Authorized to work in the US; no sponsorship needed; fine with the location.",
        "Skills: solid on Java, Spring Boot, PostgreSQL.",
    ]
    assert pack["writeup"]["availability"] == {
        "text": "Can start in about 2 weeks", "source": "screening",
    }  # fmt: skip
    assert pack["writeup"]["work_auth"] == {
        "text": "Authorized to work in the US", "source": "screening",
    }  # fmt: skip
    body = pack["email_draft"]["body"]
    assert "Pre-screen: 100/100" in body and "wants $65/hr" not in body
