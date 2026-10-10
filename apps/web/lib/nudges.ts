// --- API types (the nudges module; see apps/api/app/modules/nudges/schemas.py) ---------------

export type Trigger = "outreach_no_reply" | "prescreen_pending" | "start_confirm" | "start_checkin" | "client_followup" | "ghosting_risk";
export type RuleChannel = "auto" | "sms" | "email";
export type StepStatus = "fired" | "skipped" | "cancelled";
export type FollowUpKind = "client_followup" | "ghosting_risk";

export interface Rule {
  id: string;
  trigger: Trigger;
  enabled: boolean;
  delay_hours: number;
  max_repeats: number;
  repeat_hours: number;
  channel: RuleChannel;
  subject: string | null;
  body: string | null;
  active_since: string;
  name: string;
  description: string;
  /** What the delay counts, e.g. "hours after the message went out". */
  delay_label: string;
  /** False for the rules that make a task for the recruiter instead of a message. */
  sends_messages: boolean;
  delay_range: [number, number];
  repeats_range: [number, number];
  variables: string[];
}

export interface Rules {
  items: Rule[];
  variable_help: Record<string, string>;
}

export type RuleUpdate = Partial<Pick<Rule, "enabled" | "delay_hours" | "max_repeats" | "repeat_hours" | "channel" | "subject" | "body">>;

export interface PreviewText {
  subject: string | null;
  body: string;
}

export interface RulePreview {
  text: PreviewText | null;
  email: PreviewText | null;
  problems: string[];
}

export interface PersonRef {
  id: string;
  full_name: string;
}

export interface JobRef {
  id: string;
  title: string | null;
}

export interface FollowUp {
  id: string;
  kind: FollowUpKind;
  status: "open" | "done" | "dismissed";
  candidate: PersonRef;
  job: JobRef | null;
  submission_id: string | null;
  assigned_user_id: string | null;
  reason: string;
  due_at: string;
  snoozed_until: string | null;
}

export interface Fired {
  id: string;
  trigger: Trigger;
  status: StepStatus;
  reason: string | null;
  candidate: PersonRef;
  job: JobRef | null;
  fired_at: string;
  message_id: string | null;
  message_status: string | null;
}

export interface FollowUps {
  tasks: FollowUp[];
  fired_today: Fired[];
  /** Open and not snoozed: the sidebar's badge. */
  count: number;
}

/** The start date and rates recorded with the `placed` status. */
export interface PlacementValues {
  start_date: string;
  end_date?: string;
  bill_rate?: string;
  pay_rate?: string;
  rate_unit?: "hour" | "year";
}

// --- Labels -----------------------------------------------------------------------------------

export const TRIGGER_LABELS: Record<Trigger, string> = {
  outreach_no_reply: "No reply to outreach",
  prescreen_pending: "Pre-screen not started",
  start_confirm: "Confirm the start",
  start_checkin: "Start-day check-in",
  client_followup: "No client feedback",
  ghosting_risk: "Ghosting risk",
};

export const KIND_LABELS: Record<FollowUpKind, string> = {
  client_followup: "Client follow-up",
  ghosting_risk: "Ghosting risk",
};

export const CHANNEL_CHOICES: Record<RuleChannel, string> = {
  auto: "Text if they agreed to texts, else email",
  sms: "Text only",
  email: "Email only",
};

/** Why a step was skipped or stopped, in words. */
export const REASON_TEXT: Record<string, string> = {
  replied: "the candidate replied",
  job_closed: "the job closed or was filled",
  moved_on: "the candidate moved on in the pipeline",
  opted_out: "the candidate opted out",
  no_consent: "the candidate hasn't agreed to texts or emails",
  no_address: "there's no phone number or email address",
  invalid_address: "the number can't be texted",
  do_not_use: "the candidate is marked do not use",
  limit_reached: "the candidate already got the most messages allowed",
  no_sms_number: "no texting number is set up",
  no_postal_address: "no postal address is set up for email",
  template_error: "the message couldn't be filled in",
  already_flagged: "already flagged",
  held_for_quiet_hours: "held until quiet hours end",
  status_changed: "the client answered",
};

export function reasonText(reason: string | null): string {
  if (!reason) return "";
  return REASON_TEXT[reason] ?? reason.replace(/_/g, " ");
}

/** "48 hours" / "2 days": the delay as the rule's editor shows it. */
export function hoursText(hours: number): string {
  if (hours >= 48 && hours % 24 === 0) return `${hours / 24} days`;
  return hours === 1 ? "1 hour" : `${hours} hours`;
}

function text(metadata: Record<string, unknown>, key: string): string | undefined {
  const value = metadata[key];
  return typeof value === "string" && value.trim() !== "" ? value : undefined;
}

/** Timeline wording for the nudge, follow-up and placement activities; null for anything else. */
export function nudgeActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  const trigger = text(metadata, "trigger") as Trigger | undefined;
  const what = trigger && trigger in TRIGGER_LABELS ? TRIGGER_LABELS[trigger].toLowerCase() : "follow-up";
  const reason = text(metadata, "reason");
  switch (action) {
    case "nudge.fired":
      if (trigger === "client_followup") return "Added a reminder to follow up with the client";
      if (trigger === "ghosting_risk") return "Flagged a candidate who may have gone quiet";
      return reason === "held_for_quiet_hours" ? `Queued an automatic follow-up (${what}), held for quiet hours` : `Sent an automatic follow-up (${what})`;
    case "nudge.skipped":
      return `Skipped an automatic follow-up (${what})${reason ? `: ${reasonText(reason)}` : ""}`;
    case "nudge.cancelled":
      return `Stopped the automatic follow-ups (${what})${reason ? `: ${reasonText(reason)}` : ""}`;
    case "follow_up.created":
      return text(metadata, "kind") === "ghosting_risk" ? "Added a ghosting risk flag" : "Added a follow-up reminder for the client";
    case "follow_up.done": {
      const resolution = text(metadata, "resolution");
      return resolution && resolution !== "done" ? `Closed a follow-up: ${reasonText(resolution)}` : "Finished a follow-up";
    }
    case "follow_up.dismissed":
      return "Dismissed a follow-up";
    case "follow_up.snoozed":
      return "Snoozed a follow-up";
    case "nudge_rule.created":
      return "Created a follow-up rule";
    case "nudge_rule.updated":
      return `Changed the ${what} rule`;
    case "placement.recorded": {
      const start = text(metadata, "start_date");
      return start ? `Recorded a placement starting ${start}` : "Recorded a placement";
    }
    case "placement.updated":
      return "Changed a placement";
    default:
      return null;
  }
}
