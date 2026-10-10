"""CSV of every table on the analytics page (C7). Each export is built from the same view the
page shows, so the file and the screen can't disagree."""

from collections.abc import Callable, Sequence
from typing import Any

from app.core.csv_export import Cell, to_csv
from app.core.errors import DomainError
from app.modules.analytics import schemas
from app.modules.analytics.metrics import STAGES

Table = tuple[Sequence[str], list[Sequence[Cell]]]


def _minutes(seconds: float | None) -> float | None:
    return round(seconds / 60, 1) if seconds is not None else None


def _percent(value: float | None) -> float | None:
    return round(value * 100, 1) if value is not None else None


def _funnel(view: Any) -> Table:
    return (
        (
            "Stage",
            "Candidate and job pairs with an event in the range",
            "Ratio to the stage before, percent",
        ),
        [(s.label, s.count, _percent(s.of_previous)) for s in view.funnel],
    )


def _time_to_submit(view: Any) -> Table:
    tts: schemas.TimeToSubmitOut = view.time_to_submit
    rows: list[Sequence[Cell]] = [
        (w.week.isoformat(), w.submittals, _minutes(w.median_seconds)) for w in tts.weekly
    ]
    rows.append(("All weeks", tts.count, _minutes(tts.median_seconds)))
    return (
        "Week starting (Monday)",
        "Submittals sent that have a time to submit",
        "Median minutes",
    ), rows


def _by_recruiter(view: schemas.AgencyDashboardOut) -> Table:
    grid = view.submittals_by_recruiter
    header = ("Recruiter", *(week.isoformat() for week in grid.weeks), "Total")
    return header, [(row.name, *row.weeks, row.total) for row in grid.rows]


def _rates(label: str, rows: list[schemas.RateRowOut]) -> Table:
    return (
        (label, "Channel", "Contacted", "Replied", "Response rate percent"),
        [(r.label, r.channel, r.contacted, r.replied, _percent(r.rate)) for r in rows],
    )


def _unsubmitted(view: schemas.AgencyDashboardOut) -> Table:
    return (
        ("Job", "Client", "Recruiter", "Status", "Received", "Hours open", "Waiting approval"),
        [
            (
                j.title,
                j.client,
                j.owner,
                j.status,
                j.received_at,
                j.hours_open,
                j.pending_submittals,
            )
            for j in view.jobs_without_submittal.items
        ],
    )


def _work_done(view: Any) -> Table:
    return (
        ("Person", "Messages queued", "Matches reviewed", "Submittals made", "Submittals approved"),
        [
            (r.name, r.messages, r.matches_reviewed, r.submittals_made, r.submittals_approved)
            for r in view.work_done
        ],
    )


def _my_jobs(view: schemas.MyViewOut) -> Table:
    return (
        (
            ("Job", "Client", "Status", "Received", "Hours open")
            + tuple(label for _, label in STAGES)
            + ("Matches to review", "Waiting approval")
        ),
        [
            (
                j.title,
                j.client,
                j.status,
                j.received_at,
                j.hours_open,
                *(j.stages.get(key, 0) for key, _ in STAGES),
                j.matches_to_review,
                j.pending_submittals,
            )
            for j in view.jobs
        ],
    )


def _queue_submittals(view: schemas.MyViewOut) -> Table:
    return (
        ("Candidate", "Job", "Client", "Waiting since"),
        [
            (i.candidate, i.job_title, i.client, i.waiting_since)
            for i in view.queue.submittals.items
        ],
    )


def _queue_replies(view: schemas.MyViewOut) -> Table:
    return (
        ("Candidate", "Channel", "Job", "Reading", "Last reply"),
        [
            (i.candidate, i.channel, i.job_title, i.label, i.last_inbound_at)
            for i in view.queue.replies.items
        ],
    )


def _queue_matches(view: schemas.MyViewOut) -> Table:
    return (
        ("Job", "Client", "Matches to review", "Best score"),
        [(i.job_title, i.client, i.to_review, i.best_score) for i in view.queue.matches.items],
    )


AGENCY_TABLES: dict[str, Callable[[Any], Table]] = {
    "funnel": _funnel,
    "time_to_submit": _time_to_submit,
    "submittals_by_recruiter": _by_recruiter,
    "response_by_channel": lambda view: _rates("Channel", view.response_by_channel),
    "response_by_template": lambda view: _rates("Template", view.response_by_template),
    "jobs_without_submittal": _unsubmitted,
    "work_done": _work_done,
}
MY_TABLES: dict[str, Callable[[Any], Table]] = {
    "my_jobs": _my_jobs,
    "queue_submittals": _queue_submittals,
    "queue_replies": _queue_replies,
    "queue_matches": _queue_matches,
    "funnel": _funnel,
    "time_to_submit": _time_to_submit,
    "response_by_channel": lambda view: _rates("Channel", view.response_by_channel),
    "work_done": _work_done,
}


def table_csv(tables: dict[str, Callable[[Any], Table]], name: str, view: Any) -> bytes:
    build = tables.get(name)
    if build is None:
        raise DomainError(f"Unknown table {name!r}. Choose one of: {', '.join(tables)}.")
    header, rows = build(view)
    return to_csv(header, rows)


def filename(view_name: str, table: str, view: Any) -> str:
    first, last = view.range.start, view.range.end
    return f"analytics-{view_name}-{table.replace('_', '-')}-{first}-to-{last}.csv"
