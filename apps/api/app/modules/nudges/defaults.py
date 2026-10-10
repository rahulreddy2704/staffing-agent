"""The rules every agency starts with, and what a rule may be set to. No database access."""

from dataclasses import dataclass

from app.modules.nudges.models import RuleChannel, Trigger
from app.modules.outreach import rendering
from app.modules.outreach.models import Channel

# Variables on top of outreach's; each belongs to the rules that can fill it.
EXTRA_VARIABLES = {
    "start_date": (Trigger.START_CONFIRM, Trigger.START_CHECKIN),
    "screening_link": (Trigger.PRESCREEN_PENDING,),
}
VARIABLE_HELP = {
    "first_name": "The candidate's first name",
    "job_title": "The job's title",
    "recruiter_name": "The recruiter who sent the first message",
    "agency_name": "Your agency's name",
    "start_date": "When the assignment starts, e.g. Monday, Oct 12",
    "screening_link": "The candidate's pre-screen link",
}


@dataclass(frozen=True, slots=True)
class Spec:
    trigger: Trigger
    name: str
    description: str
    delay_hours: int
    max_repeats: int
    repeat_hours: int
    subject: str | None
    body: str | None
    # What the delay counts, for the settings page.
    delay_label: str
    # Inclusive limits for the delay and the repeats.
    delay_range: tuple[int, int] = (1, 720)
    repeats_range: tuple[int, int] = (1, 1)

    @property
    def sends_messages(self) -> bool:
        return self.body is not None


SPECS: tuple[Spec, ...] = (
    Spec(
        Trigger.OUTREACH_NO_REPLY,
        "No reply to outreach",
        "Nudge a candidate who hasn't answered our text or email.",
        24,
        2,
        24,
        "Following up: {{job_title}}",
        "Hi {{first_name}}, {{recruiter_name}} with {{agency_name}}. Just following up on the"
        " {{job_title}} role I reached out about. Are you still interested? A quick reply works.",
        "hours after the message went out",
        repeats_range=(1, 5),
    ),
    Spec(
        Trigger.PRESCREEN_PENDING,
        "Pre-screen not started",
        "Remind a candidate who got a pre-screen link and hasn't started it.",
        24,
        2,
        24,
        "Your next step: {{job_title}}",
        "Hi {{first_name}}, a quick reminder about the {{job_title}} role: the short questions"
        " take about 5 minutes. {{screening_link}}",
        "hours after the link went out",
        repeats_range=(1, 5),
    ),
    Spec(
        Trigger.START_CONFIRM,
        "Confirm the start",
        "Ask a placed candidate to confirm they're starting.",
        48,
        1,
        24,
        "Confirming your start: {{job_title}}",
        "Hi {{first_name}}, {{recruiter_name}} with {{agency_name}}. Your {{job_title}}"
        " assignment starts on {{start_date}}. Can you confirm you're all set? Reply here if"
        " anything has changed.",
        "hours before the start day (9 am)",
        delay_range=(1, 336),
        repeats_range=(1, 3),
    ),
    Spec(
        Trigger.START_CHECKIN,
        "Start-day check-in",
        "Check in with a placed candidate on their first day.",
        0,
        1,
        24,
        "Your first day: {{job_title}}",
        "Hi {{first_name}}, {{recruiter_name}} with {{agency_name}}. Today's your first day on"
        " the {{job_title}} assignment. Reply here if you need anything.",
        "hours after 9 am on the start day",
        delay_range=(0, 72),
    ),
    Spec(
        Trigger.CLIENT_FOLLOWUP,
        "No client feedback",
        "Remind the recruiter to follow up when a submittal gets no news from the client.",
        48,
        3,
        48,
        None,
        None,
        "hours with no status change",
        repeats_range=(1, 5),
    ),
    Spec(
        Trigger.GHOSTING_RISK,
        "Ghosting risk",
        "Flag a candidate who hasn't answered several nudges.",
        24,
        2,
        24,
        None,
        None,
        "hours after the last nudge",
        # Here "repeats" is how many unanswered nudges make a flag.
        repeats_range=(1, 5),
    ),
)
SPEC = {spec.trigger: spec for spec in SPECS}


def variables_for(trigger: Trigger) -> tuple[str, ...]:
    """What a rule's template may use."""
    own = tuple(name for name, rules in EXTRA_VARIABLES.items() if trigger in rules)
    return tuple(v for v in rendering.VARIABLES if v != "personal_note") + own


def template_problems(
    trigger: Trigger, channel: RuleChannel, subject: str | None, body: str | None
) -> list[str]:
    """Everything wrong with a rule's template, for the editor and for saving."""
    if not SPEC[trigger].sends_messages:
        return []
    body = body or ""
    allowed = variables_for(trigger)
    problems = []
    used = rendering.variables_in(subject, body)
    wrong = sorted(used - set(allowed))
    if wrong:
        problems.append("Can't use here: " + ", ".join("{{" + v + "}}" for v in wrong))
    # The outreach checks for length, a missing subject and a blank message, per channel.
    extra = tuple(EXTRA_VARIABLES)
    checks = {RuleChannel.SMS: (Channel.SMS,), RuleChannel.EMAIL: (Channel.EMAIL,)}
    for channel_ in checks.get(channel, (Channel.SMS, Channel.EMAIL)):
        found = rendering.template_problems(
            channel_, subject if channel_ is Channel.EMAIL else None, body, extra
        )
        problems += [p for p in found if p not in problems and not p.startswith("Unknown")]
    return problems
