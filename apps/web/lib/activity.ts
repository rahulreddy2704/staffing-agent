import { MATCH_REASON_LABELS, fieldLabel } from "@/lib/candidates";
import { JOB_STATUS_LABELS } from "@/lib/jobs";
import { BENCH_STATUS_LABELS } from "@/lib/bench";
import { CHANNEL_LABELS, REJECTION_LABELS, type ContactChannel, type RejectionReason } from "@/lib/matching";
import { nudgeActivityLabel } from "@/lib/nudges";
import type { BenchStatus } from "@/lib/types";
import { roleLabel } from "@/lib/format";
import type { Activity, JobStatus, MatchReason } from "@/lib/types";

const listFormatter = new Intl.ListFormat("en", { style: "long", type: "conjunction" });

function text(metadata: Record<string, unknown>, key: string): string | undefined {
  const value = metadata[key];
  return typeof value === "string" && value.trim() !== "" ? value : undefined;
}

function fields(metadata: Record<string, unknown>): string[] {
  return Array.isArray(metadata.fields)
    ? metadata.fields.filter((field): field is string => typeof field === "string")
    : [];
}

function count(metadata: Record<string, unknown>, key: string): number {
  const value = metadata[key];
  return typeof value === "number" ? value : 0;
}

function matchedOn(metadata: Record<string, unknown>): string {
  const reason = text(metadata, "matched_on");
  return reason && reason in MATCH_REASON_LABELS ? ` (${MATCH_REASON_LABELS[reason as MatchReason]})` : "";
}

function asRole(metadata: Record<string, unknown>): string {
  const role = text(metadata, "role");
  return role ? ` as ${roleLabel(role).toLowerCase()}` : "";
}

/** "Olivia Park", or "System" / "AI" for non-user actors. */
export function activityActorName(activity: Activity): string {
  if (activity.actor_type === "system") return "System";
  if (activity.actor_type === "ai") return "AI";
  return activity.actor?.name || "Unknown user";
}

/** Human-readable label for an activity; falls back to the raw action name. */
export function activityLabel(activity: Activity): string {
  const metadata = activity.metadata ?? {};
  const email = text(metadata, "email");

  switch (activity.action) {
    case "agency.created": {
      const name = text(metadata, "name");
      return name ? `Created the agency ${name}` : "Created the agency";
    }
    case "user.created": {
      const via = text(metadata, "via");
      if (via === "signup") return `Signed up${asRole(metadata)}`;
      if (via === "invite") return `Joined the team${asRole(metadata)}`;
      return `Added ${email ?? "a user"}${asRole(metadata)}`;
    }
    case "user.updated": {
      const fields = Array.isArray(metadata.fields)
        ? metadata.fields.filter((field): field is string => typeof field === "string")
        : [];
      if (fields.length === 0) return "Updated their profile";
      return `Updated their ${listFormatter.format(fields.map((field) => field.replace(/_/g, " ")))}`;
    }
    case "user.logged_in":
      return "Signed in";
    case "user.login_failed":
      return text(metadata, "reason") === "inactive"
        ? "Blocked a sign-in to a deactivated account"
        : "Recorded a failed sign-in attempt";
    case "user.password_changed":
      return "Changed their password";
    case "user.deactivated":
      return "Deactivated a teammate";
    case "user.reactivated":
      return "Reactivated a teammate";
    case "user.password_reset_created":
      return "Made a password reset link for a teammate";
    case "user.password_reset":
      return "Set a new password with a reset link";
    case "invite.created":
      return `Invited ${email ?? "a teammate"}${asRole(metadata)}`;
    case "invite.resent":
      return email ? `Resent the invite to ${email}` : "Resent an invite";
    case "invite.revoked":
      return email ? `Revoked the invite for ${email}` : "Revoked an invite";
    case "invite.accepted":
      return `Accepted the invite${asRole(metadata)}`;
    case "invite.sent":
      return email ? `Invite email sent to ${email}` : "Invite email sent";
    default:
      return (
        candidateActivityLabel(activity.action, metadata) ??
        jobActivityLabel(activity.action, metadata) ??
        matchActivityLabel(activity.action, metadata) ??
        sourceActivityLabel(activity.action, metadata) ??
        requirementActivityLabel(activity.action, metadata) ??
        submissionActivityLabel(activity.action, metadata) ??
        hotlistActivityLabel(activity.action, metadata) ??
        preparationActivityLabel(activity.action, metadata) ??
        nudgeActivityLabel(activity.action, metadata) ??
        activity.action
      );
  }
}

const SUBMISSION_STATUS_TEXT: Record<string, string> = {
  ready: "ready",
  pending_approval: "waiting for approval",
  applied: "applied",
  vendor_ack: "vendor acknowledged",
  interview: "interview",
  rejected: "rejected",
  placed: "placed",
  withdrawn: "withdrawn",
};

function submissionActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  const client = text(metadata, "end_client");
  const forClient = client ? ` for ${client}` : "";
  switch (action) {
    case "submission.created":
      return `Prepared an application${forClient}`;
    case "submission.updated":
      return `Changed an application's details${forClient}`;
    case "submission.applied": {
      const via = text(metadata, "via");
      const how = via === "email" ? " by email" : via === "extension" ? " with the Chrome extension" : "";
      return `Applied a consultant${forClient}${how}`;
    }
    case "submission.status_changed": {
      const to = text(metadata, "to") ?? "";
      return `Moved a submission${forClient} to ${SUBMISSION_STATUS_TEXT[to] ?? to}`;
    }
    case "submittal.created":
      return `Made a submittal${forClient}`;
    case "submittal.regenerated":
      return `Rebuilt a submittal${forClient}`;
    case "submittal.edited":
      return `Edited a submittal${forClient}`;
    case "submittal.approved":
      return `Approved a submittal${forClient}`;
    case "submittal.rejected":
      return `Turned down a submittal${forClient}`;
    case "submission.followed_up":
      return `Followed up with the vendor${forClient}`;
    case "submission.email_queued":
      return `Sent a vendor email to ${text(metadata, "to") ?? "the vendor"}`;
    case "submission.email_sent":
      return `The vendor email to ${text(metadata, "to") ?? "the vendor"} went out`;
    case "submission.email_failed": {
      const error = text(metadata, "error");
      return error ? `A vendor email couldn't be sent: ${error}` : "A vendor email couldn't be sent";
    }
    case "user_mailbox.connected":
      return `Connected the mailbox ${text(metadata, "from_email") ?? ""}`.trim();
    case "user_mailbox.updated":
      return "Changed their mailbox settings";
    case "user_mailbox.tested":
      return "Tested their mailbox";
    case "user_mailbox.test_failed":
      return "Their mailbox test failed";
    case "user_mailbox.disconnected":
      return "Disconnected their mailbox";
    case "extension_token.created":
      return "Connected the Chrome extension";
    case "extension_token.revoked":
      return "Disconnected a Chrome extension";
    default:
      return null;
  }
}

function sourceActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  const name = text(metadata, "name") ?? "a requirement source";
  switch (action) {
    case "source.created":
      return `Added the source ${name}`;
    case "source.updated": {
      const changed = fields(metadata).map((field) => (field === "secret" ? "credentials" : field.replace(/_/g, " ")));
      return changed.length ? `Changed ${name}'s ${listFormatter.format(changed)}` : `Edited ${name}`;
    }
    case "source.deleted":
      return `Deleted the source ${name}`;
    case "source.ran":
      return `Checked ${name}: ${count(metadata, "created")} new, ${count(metadata, "duplicates")} repeats`;
    case "source.failed": {
      const error = text(metadata, "error");
      return error ? `Couldn't check ${name}: ${error}` : `Couldn't check ${name}`;
    }
    default:
      return null;
  }
}

function requirementActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  switch (action) {
    case "requirement.created": {
      const vendor = text(metadata, "vendor");
      const base = vendor ? `Added a requirement from ${vendor}` : "Added a requirement";
      return metadata.duplicate === true ? `${base} (a role another vendor posted too)` : base;
    }
    case "requirement.updated": {
      const changed = fields(metadata).map((field) => field.replace(/_/g, " "));
      return changed.length ? `Corrected the ${listFormatter.format(changed)}` : "Edited the requirement";
    }
    case "requirement.grouped":
      return "Found the same role from another vendor";
    case "requirement.ungrouped":
      return "Marked it as a different role from its group";
    case "vendor.created": {
      const company = text(metadata, "company");
      return company ? `Added the vendor ${company}` : "Added a vendor";
    }
    case "vendor.updated": {
      const changed = fields(metadata).map((field) => field.replace(/_/g, " "));
      return changed.length ? `Edited the vendor's ${listFormatter.format(changed)}` : "Edited a vendor";
    }
    default:
      return null;
  }
}

function benchStatus(value: string | undefined, prefix: string): string {
  return value && value in BENCH_STATUS_LABELS ? `${prefix}${BENCH_STATUS_LABELS[value as BenchStatus].toLowerCase()}` : "";
}

function candidateActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  const filename = text(metadata, "filename");
  const file = filename ? ` ${filename}` : " a resume";
  switch (action) {
    case "candidate.created":
      if (text(metadata, "via") === "csv") return "Imported the candidate from a CSV file";
      return filename ? `Created the candidate from ${filename}` : "Created the candidate from a resume";
    case "candidate.merged":
      if (text(metadata, "matched_on") === "uploaded_to_candidate") return `Added a new resume version${filename ? `, ${filename}` : ""}`;
      if (text(metadata, "via") === "csv") return `Updated from a CSV import${matchedOn(metadata)}`;
      return `Merged a newer resume${matchedOn(metadata)}`;
    case "candidate.updated": {
      const changed = fields(metadata);
      return changed.length ? `Edited ${listFormatter.format(changed.map(fieldLabel))}` : "Edited the candidate";
    }
    case "candidate.embedded":
      return "Refreshed the search profile";
    case "candidate.exported":
      return "Exported the candidate's data";
    case "candidate.anonymised":
      return "Anonymised the candidate";
    case "candidate.deleted":
      return "Deleted a candidate";
    case "candidate.bench_added":
      return `Added to the bench${benchStatus(text(metadata, "status"), " as ")}`;
    case "candidate.bench_removed":
      return "Removed from the bench";
    case "candidate.bench_status_changed":
      return `Changed the bench status from${benchStatus(text(metadata, "from"), " ")} to${benchStatus(text(metadata, "to"), " ")}`;
    case "agency.settings_updated":
      return metadata.bench_sales_enabled === false ? "Turned off Bench Sales" : metadata.bench_sales_enabled === true ? "Turned on Bench Sales" : "Changed the agency settings";
    case "resume.uploaded":
      return `Uploaded${file}`;
    case "resume.parsed":
      return `Parsed${file}`;
    case "resume.parse_failed": {
      const error = text(metadata, "error");
      return `Couldn't parse${file}${error ? `: ${error}` : ""}`;
    }
    case "resume.duplicate":
      return filename ? `${filename} is already on file` : "A duplicate resume was uploaded";
    case "resume.retry_requested":
      return `Retried parsing${file}`;
    case "import.created":
      if (text(metadata, "kind") === "csv") return `Uploaded a CSV file${filename ? `, ${filename}` : ""}`;
      return "Started a resume upload";
    case "import.started":
      return "Started a CSV import";
    case "import.completed":
      return `Finished a CSV import: ${count(metadata, "created")} created, ${count(metadata, "merged")} merged`;
    case "import.failed":
      return "A CSV import failed";
    default:
      return null;
  }
}

const JOB_VIA: Record<string, string> = {
  manual: "Added a job order by hand",
  paste: "Pasted a job order",
  email: "Received a job order by email",
};

function statusLabel(value: string | undefined): string {
  return value && value in JOB_STATUS_LABELS ? JOB_STATUS_LABELS[value as JobStatus].toLowerCase() : "unknown";
}

function jobActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  switch (action) {
    case "job.created": {
      const via = text(metadata, "via") ?? "";
      const label = JOB_VIA[via] ?? "Created a job order";
      const sender = text(metadata, "from");
      return via === "email" && sender ? `${label} from ${sender}` : label;
    }
    case "job.parsed":
      return "Read the job order's requirements";
    case "job.parse_failed": {
      const error = text(metadata, "error");
      return error ? `Couldn't read the job order: ${error}` : "Couldn't read the job order";
    }
    case "job.reparse_requested":
      return "Asked to read the job order again";
    case "job.updated": {
      const changed = fields(metadata).map((field) => field.replace(/_/g, " "));
      return changed.length ? `Edited ${listFormatter.format(changed)}` : "Edited the job order";
    }
    case "job.activated":
      return "Activated the job";
    case "job.status_changed":
      return `Changed the status from ${statusLabel(text(metadata, "from"))} to ${statusLabel(text(metadata, "to"))}`;
    case "client.created": {
      const name = text(metadata, "name");
      return name ? `Added the client ${name}` : "Added a client";
    }
    case "client.updated":
      return "Edited a client";
    case "intake_address.rotated":
      return "Changed the job order email address";
    default:
      return null;
  }
}

const RUN_TRIGGERS: Record<string, string> = {
  activation: "Started matching when the job was activated",
  reactivation: "Started matching when the job was made active again",
  manual: "Re-ran matching",
};

const HOTLIST_TRIGGERS: Record<string, string> = {
  schedule: "Started the morning hotlists",
  new_job: "Refreshed the hotlists for new jobs",
  manual: "Refreshed hotlists",
};

function hotlistActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  const job = text(metadata, "job_title");
  const forJob = job ? ` ${job}` : " a job";
  switch (action) {
    case "analytics.weekly_digest_sent":
      return "Emailed the weekly recruiting summary";
    case "bench.weekly_digest_sent": {
      const people = count(metadata, "recipients");
      return `Sent the weekly bench email to ${people} ${people === 1 ? "owner" : "owners"}`;
    }
    case "hotlists.requested":
      return HOTLIST_TRIGGERS[text(metadata, "trigger") ?? ""] ?? "Refreshed hotlists";
    case "hotlist_run.completed": {
      const ranked = count(metadata, "ranked");
      const by = text(metadata, "ranker") === "ai" ? "by AI" : "by rules";
      return `Listed ${ranked} ${ranked === 1 ? "job" : "jobs"} on a hotlist ${by}`;
    }
    case "hotlist_run.failed":
      return "A hotlist couldn't be made";
    case "hotlist_item.shortlisted":
      return `Shortlisted${forJob} on a hotlist`;
    case "hotlist_item.rejected": {
      const reason = text(metadata, "reason");
      const label = reason && reason in REJECTION_LABELS ? REJECTION_LABELS[reason as RejectionReason].toLowerCase() : null;
      return `Marked${forJob} not a fit on a hotlist${label ? ` (${label})` : ""}`;
    }
    case "hotlist_item.reset":
      return `Moved${forJob} back to new on a hotlist`;
    default:
      return null;
  }
}

const RTR_METHODS: Record<string, string> = {
  email: "by email",
  phone: "by phone",
  text: "by text",
  signed_document: "with a signed RTR",
};

function preparationActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  switch (action) {
    case "verification.recorded":
      return metadata.passed_all === true ? "Checked a consultant: every check passed" : "Checked a consultant: some checks failed";
    case "verification.overridden": {
      const reason = text(metadata, "reason");
      return `Overrode failed checks${reason ? `: ${reason}` : ""}`;
    }
    case "rtr.confirmed": {
      const method = text(metadata, "method");
      return `Recorded the right to represent${method && RTR_METHODS[method] ? ` ${RTR_METHODS[method]}` : ""}`;
    }
    case "rtr.withdrawn":
      return "Withdrew the right to represent";
    case "tailored_resume.requested":
      return "Started tailoring a resume";
    case "tailored_resume.generated":
      return text(metadata, "mode") === "ai" ? "Tailored a resume with AI" : "Tailored a resume (reordered, no rewording)";
    case "tailored_resume.failed":
      return "Tailoring a resume failed";
    case "tailored_resume.edited":
      return "Edited a tailored resume";
    case "tailored_resume.approved":
      return "Approved a tailored resume";
    default:
      return null;
  }
}

function matchActivityLabel(action: string, metadata: Record<string, unknown>): string | null {
  const job = text(metadata, "job_title");
  const forJob = job ? ` for ${job}` : "";
  switch (action) {
    case "match_run.requested":
      return RUN_TRIGGERS[text(metadata, "trigger") ?? ""] ?? "Started matching";
    case "match_run.completed": {
      const ranked = count(metadata, "ranked");
      const by = text(metadata, "ranker") === "ai" ? "by AI" : "by rules";
      return `Ranked ${ranked} ${ranked === 1 ? "candidate" : "candidates"} ${by}`;
    }
    case "match_run.failed":
      return "Matching failed";
    case "match.shortlisted":
      return `Shortlisted${forJob}`;
    case "match.rejected": {
      const reason = text(metadata, "reason");
      const label = reason && reason in REJECTION_LABELS ? REJECTION_LABELS[reason as RejectionReason].toLowerCase() : null;
      return `Marked not a fit${forJob}${label ? ` (${label})` : ""}`;
    }
    case "match.reset":
      return `Moved back to new${forJob}`;
    case "match.contacted": {
      const channel = text(metadata, "channel");
      const how = channel && channel in CHANNEL_LABELS ? ` ${CHANNEL_LABELS[channel as ContactChannel]}` : "";
      return `Contacted${how}${job ? ` about ${job}` : ""}`;
    }
    default:
      return null;
  }
}
