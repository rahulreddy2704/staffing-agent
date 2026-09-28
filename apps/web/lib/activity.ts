import { MATCH_REASON_LABELS, fieldLabel } from "@/lib/candidates";
import { JOB_STATUS_LABELS } from "@/lib/jobs";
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
        candidateActivityLabel(activity.action, metadata) ?? jobActivityLabel(activity.action, metadata) ?? activity.action
      );
  }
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
