import type { SubmissionEmail, SubmissionStatus } from "@/lib/submissions";
import type { RateUnit } from "@/lib/types";

// --- API types (apps/api/app/modules/submittals/schemas.py) -----------------------------------

export type ClientStatus = "ready" | "pending_approval" | "sent" | "client_reviewing" | "interview" | "rejected" | "placed" | "withdrawn";
export type MovableStatus = "sent" | "client_reviewing" | "interview" | "rejected" | "placed";
export type QueueFilter = "pending" | "sent" | "all";
export type Delivery = "email" | "download";

export interface FitLine {
  text: string;
  sources: string[];
  origin: "ai" | "rules" | "recruiter";
}

export interface SkillRow {
  skill: string;
  kind: "must" | "nice";
  found: boolean;
  evidence: string | null;
}

export interface Fact {
  text: string;
  source: "submission" | "screening" | "profile" | "recruiter";
}

export interface Writeup {
  fit: FitLine[];
  skills: SkillRow[];
  rate: Fact | null;
  availability: Fact | null;
  work_auth: Fact | null;
  screening: {
    score: number | null;
    highlights: string[];
    red_flags: string[];
    completed_at: string | null;
  } | null;
}

export interface Submittal {
  id: string;
  status: SubmissionStatus;
  client_status: ClientStatus;
  candidate: { id: string; full_name: string; title: string | null };
  job: { id: string; title: string | null; received_at: string; owner_user_id: string | null };
  client: { id: string; name: string } | null;
  end_client: string | null;
  rate_submitted: string | null;
  rate_unit: RateUnit | null;
  created_by: { id: string; name: string } | null;
  created_at: string;
  status_changed_at: string;
  sent_at: string | null;
  time_to_submit_seconds: number | null;
  approved_at: string | null;
  approved_by: { id: string; name: string } | null;
  delivery: Delivery | null;
  decision_note: string | null;
  mode: "ai" | "rules";
  warning: string | null;
  generation_ms: number;
  generated_at: string;
  /** A fingerprint of the resume and write-up; approving sends back the one reviewed. */
  version: string;
  resume_source: "tailored" | "base";
  writeup: Writeup;
  blocked: { text: string; reason: string }[];
  email: SubmissionEmail | null;
  can_approve: boolean;
  duplicate_window_days: number | null;
}

export interface SubmittalDetail extends Submittal {
  email_draft: {
    to: string | null;
    subject: string;
    body: string;
    from_email: string | null;
  } | null;
}

export interface SubmittalList {
  items: Submittal[];
  total: number;
  pending: number;
}

// --- Labels -----------------------------------------------------------------------------------

export const CLIENT_STATUS_LABELS: Record<ClientStatus, string> = {
  ready: "Ready",
  pending_approval: "Waiting for approval",
  sent: "Sent",
  client_reviewing: "Client reviewing",
  interview: "Interview",
  rejected: "Rejected",
  placed: "Placed",
  withdrawn: "Withdrawn",
};

export const MOVE_TO: MovableStatus[] = ["sent", "client_reviewing", "interview", "rejected", "placed"];

export const QUEUE_TABS: { value: QueueFilter; label: string }[] = [
  { value: "pending", label: "Waiting for approval" },
  { value: "sent", label: "Sent" },
  { value: "all", label: "All" },
];

export const FACT_SOURCE_LABELS: Record<Fact["source"], string> = {
  submission: "your submitted rate",
  screening: "pre-screen",
  profile: "profile",
  recruiter: "edited",
};

export function parseQueueFilter(value: string | string[] | undefined): QueueFilter {
  return value === "sent" || value === "all" ? value : "pending";
}

/** "3h 20m" from seconds: how long after the job came in it was sent. */
export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

export function resumeUrl(id: string, format: "pdf" | "docx"): string {
  return `/api/v1/submittals/${encodeURIComponent(id)}/resume?format=${format}`;
}
