import { roleLabel } from "@/lib/format";
import type { Activity } from "@/lib/types";

const listFormatter = new Intl.ListFormat("en", { style: "long", type: "conjunction" });

function text(metadata: Record<string, unknown>, key: string): string | undefined {
  const value = metadata[key];
  return typeof value === "string" && value.trim() !== "" ? value : undefined;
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
      return activity.action;
  }
}
