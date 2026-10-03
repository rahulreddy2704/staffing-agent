import type { ApplyMethod } from "@/lib/requirements";
import type { BenchStatus, RateUnit, WorkAuthorization } from "@/lib/types";

// --- API types (apps/api/app/modules/submissions, mailboxes and extension schemas) -----------

export type SubmissionStatus = "ready" | "pending_approval" | "applied" | "vendor_ack" | "interview" | "rejected" | "placed" | "withdrawn";
export type AppliedVia = "portal" | "email" | "extension";
export type EmailStatus = "queued" | "sent" | "failed";
export type ResumeKind = "tailored" | "base" | "submittal";

export interface SubmissionEmail {
  id: string;
  to_email: string;
  cc_email: string | null;
  subject: string;
  status: EmailStatus;
  resume_kind: ResumeKind | null;
  attachment_name: string | null;
  error: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface Submission {
  id: string;
  candidate: {
    id: string;
    full_name: string;
    title: string | null;
    work_authorization: WorkAuthorization | null;
    is_bench: boolean;
    bench_status: BenchStatus | null;
  };
  job: { id: string; title: string | null };
  vendor_id: string | null;
  tailored_resume_id: string | null;
  end_client: string | null;
  method: ApplyMethod;
  posting_url: string | null;
  vendor_contact_email: string | null;
  rate_submitted: string | null;
  rate_unit: RateUnit | null;
  rtr_confirmed_at: string | null;
  status: SubmissionStatus;
  status_changed_at: string;
  applied_at: string | null;
  applied_by: { id: string; name: string } | null;
  applied_via: AppliedVia | null;
  note: string | null;
  created_at: string;
  email: SubmissionEmail | null;
}

export interface ApplyTarget {
  method: ApplyMethod;
  url: string | null;
  site: string | null;
  label: string;
}

export interface ApplyResult {
  submission: Submission;
  target: ApplyTarget;
  resume: { kind: ResumeKind; filename: string | null; download_url: string } | null;
  email_draft: { to: string | null; subject: string; body: string; from_email: string | null } | null;
  readiness: { status: string; blocking: string[] } | null;
}

export interface ApplyDetails {
  end_client?: string | null;
  vendor_contact_email?: string | null;
  rate_submitted?: number | null;
  rate_unit?: RateUnit | null;
  rtr_confirmed: boolean;
  note?: string | null;
}

export type MailboxSecurity = "ssl" | "starttls";

export interface Mailbox {
  from_name: string | null;
  from_email: string;
  smtp_host: string;
  smtp_port: number;
  security: MailboxSecurity;
  username: string;
  has_password: boolean;
  verified_at: string | null;
  last_error: string | null;
  last_used_at: string | null;
  updated_at: string;
}

export interface ExtensionToken {
  id: string;
  label: string;
  token_prefix: string;
  created_at: string;
  expires_at: string;
  last_used_at: string | null;
}

export interface ExtensionTokenCreated extends ExtensionToken {
  token: string;
}

// --- Labels -----------------------------------------------------------------------------------

export const SUBMISSION_STATUS_LABELS: Record<SubmissionStatus, string> = {
  ready: "Ready to apply",
  pending_approval: "Waiting for approval",
  applied: "Applied",
  vendor_ack: "Vendor acknowledged",
  interview: "Interview",
  rejected: "Rejected",
  placed: "Placed",
  withdrawn: "Withdrawn",
};

export const APPLIED_VIA_LABELS: Record<AppliedVia, string> = {
  portal: "on the site",
  email: "by email",
  extension: "with the extension",
};

/** Outgoing mail presets. Gmail needs an app password (2-Step Verification must be on). */
export const MAILBOX_PRESETS = [
  { id: "gmail", label: "Gmail or Google Workspace", host: "smtp.gmail.com", port: 465, security: "ssl" },
  { id: "zoho", label: "Zoho Mail", host: "smtp.zoho.com", port: 465, security: "ssl" },
  { id: "custom", label: "Other (enter the server)", host: "", port: 587, security: "starttls" },
] as const satisfies readonly { id: string; label: string; host: string; port: number; security: MailboxSecurity }[];

export type MailboxPresetId = (typeof MAILBOX_PRESETS)[number]["id"];

export function presetFor(host: string): MailboxPresetId {
  return MAILBOX_PRESETS.find((preset) => preset.host && preset.host === host)?.id ?? "custom";
}

/** Sent statuses: the profile went out (possibly withdrawn later). */
export function wentOut(submission: Pick<Submission, "applied_at">): boolean {
  return submission.applied_at !== null;
}

export function submissionRate(submission: Pick<Submission, "rate_submitted" | "rate_unit">): string | null {
  if (submission.rate_submitted === null || submission.rate_unit === null) return null;
  const amount = Number(submission.rate_submitted).toLocaleString("en-US", { maximumFractionDigits: 2 });
  return submission.rate_unit === "hour" ? `$${amount}/hr` : `$${amount}/yr`;
}

/** Starts a download of the resume through the same-origin API (the session cookie goes along). */
export function downloadResume(url: string): void {
  const link = document.createElement("a");
  link.href = url;
  link.download = "";
  link.rel = "noopener";
  document.body.append(link);
  link.click();
  link.remove();
}
