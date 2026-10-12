"""A route inventory: every route of the recruiting modules is gated (see auth/access.py) or on
an explicit list of routes that are open on purpose. A new route fails this test until someone
decides which."""

from fastapi.routing import APIRoute

from app.modules.analytics.router import router as analytics
from app.modules.auth import access
from app.modules.hotlists.router import router as hotlists
from app.modules.jobs.router import router as jobs
from app.modules.matching.router import router as matching
from app.modules.nudges.router import router as nudges
from app.modules.outreach.router import router as outreach
from app.modules.preparation.router import router as preparation
from app.modules.prescreen.router import router as prescreen
from app.modules.scheduling.router import router as scheduling
from app.modules.submissions.router import router as submissions
from app.modules.submittals.router import router as submittals

GATES = {
    access.require_recruitment,
    access.job_scope,
    access.match_scope,
    access.submission_scope,
    access.tailored_scope,
    access.verification_scope,
    access.hotlist_item_scope,
}
ROUTERS = (
    jobs,
    matching,
    outreach,
    prescreen,
    scheduling,
    submittals,
    preparation,
    submissions,
    hotlists,
    analytics,
    nudges,
)

OPEN_ON_PURPOSE = {
    # Webhooks and the pages a candidate was sent: a candidate can always opt out or answer.
    ("POST", "/inbound/email/{secret}"),
    ("POST", "/inbound/sms/{secret}"),
    ("POST", "/inbound/sms-status/{secret}"),
    ("GET", "/unsubscribe/{token}"),
    ("POST", "/unsubscribe/{token}"),
    ("GET", "/screens/{token}"),
    ("POST", "/screens/{token}/answers"),
    ("GET", "/schedule/{token}"),
    ("POST", "/schedule/{token}/book"),
    ("POST", "/schedule/{token}/reschedule"),
    ("POST", "/schedule/{token}/cancel"),
    ("POST", "/schedule/{token}/other-times"),
    ("GET", "/schedule/{token}/calendar.ics"),
    # Checked in the handler: the client job order list needs Recruitment, requirements don't.
    ("GET", "/jobs"),
    # Shared with Bench Sales: rows of client job orders are filtered out for users without
    # Recruitment (`requirements_only`), and refreshing a hotlist is a bench action.
    ("GET", "/submissions"),
    ("GET", "/submissions/export.csv"),
    ("GET", "/candidates/{candidate_id}/submissions"),
    ("GET", "/hotlists"),
    ("POST", "/hotlists/refresh"),
    ("GET", "/candidates/{candidate_id}/hotlist"),
    ("POST", "/candidates/{candidate_id}/hotlist/refresh"),
}


def test_every_route_of_the_recruiting_modules_is_gated_or_open_on_purpose():
    ungated, stale = [], set(OPEN_ON_PURPOSE)
    for router in ROUTERS:
        for route in router.routes:
            assert isinstance(route, APIRoute)
            gated = any(dep.call in GATES for dep in route.dependant.dependencies)
            for method in route.methods - {"HEAD", "OPTIONS"}:
                key = (method, route.path)
                stale.discard(key)
                if not gated and key not in OPEN_ON_PURPOSE:
                    ungated.append(key)
    assert not ungated, f"routes with no Recruitment gate: {sorted(ungated)}"
    assert not stale, f"open-on-purpose routes that no longer exist: {sorted(stale)}"
