import type { BenchStatus, JobStatus, WorkAuthorization } from "@/lib/types";

// --- API types (apps/api/app/modules/preparation/schemas.py) ---------------------------------

export type CheckStatus = "passed" | "failed" | "unknown";
export type ReadinessStatus = "passed" | "overridden" | "failed" | "not_verified";
export type TailoringStatus = "generating" | "draft" | "approved" | "failed";
export type TailoringMode = "ai" | "rules";
export type RtrMethod = "email" | "phone" | "text" | "signed_document" | "other";

type Person = { id: string; name: string } | null;

export interface Check {
  name: string;
  label: string;
  status: CheckStatus;
  detail: string;
}

export interface Verification {
  id: string;
  checks: Check[];
  passed_all: boolean;
  overridden_by: Person;
  override_reason: string | null;
  overridden_at: string | null;
  /** "name: detail" of each failing check the override accepted. */
  overridden_checks: string[];
  created_at: string;
}

/** A tailored resume's diff against its base (apps/api/app/modules/preparation/changes.py). */
export interface TailoredDiff {
  summary?: { before: string[]; after: string[]; changed: boolean };
  skills?: { before: string[]; after: string[]; moved_up: string[]; left_out: string[] };
  bullets?: { id: string; where: string; before: string; after: string; reworded: boolean; moved_up: boolean; hidden: boolean }[];
  counts?: { reworded: number; moved_up: number; hidden: number };
}

export interface SummaryItem {
  text: string;
  /** Base resume pieces the sentence traces to ("s0", "r1b2"). */
  sources: string[];
  origin: string;
}

export interface TailoredContent {
  summary?: SummaryItem[];
  skills?: string[];
  hidden?: string[];
}

export interface TailoredResume {
  id: string;
  candidate_id: string;
  job_id: string;
  base_resume_id: string;
  status: TailoringStatus;
  mode: TailoringMode | null;
  content: TailoredContent;
  diff: TailoredDiff;
  /** Lines the AI wrote that didn't trace to the base resume, so they were left out. */
  blocked: { where: string; text: string; reason: string }[];
  warning: string | null;
  error: string | null;
  prompt_id: string | null;
  model: string | null;
  approved_by: Person;
  approved_at: string | null;
  edited_at: string | null;
  created_at: string;
  stale: boolean;
}

export interface Rtr {
  method: RtrMethod;
  note: string | null;
  confirmed_by: Person;
  confirmed_at: string;
}

export interface Preparation {
  candidate: {
    id: string;
    full_name: string;
    title: string | null;
    work_authorization: WorkAuthorization | null;
    is_bench: boolean;
    bench_status: BenchStatus | null;
    days_on_bench: number | null;
  };
  job: { id: string; title: string | null; status: JobStatus };
  base_resume: { id: string; filename: string; version: number | null; created_at: string } | null;
  tailored_resume: TailoredResume | null;
  verification: Verification | null;
  rtr: Rtr | null;
  readiness: { status: ReadinessStatus; blocking: string[]; tailored_resume_id: string | null };
}

export interface TailoredEdit {
  summary?: string | null;
  skills?: string[];
  bullets?: { id: string; text: string | null }[];
  hidden?: string[];
}

// --- Labels and helpers -----------------------------------------------------------------------

export const RTR_METHOD_LABELS: Record<RtrMethod, string> = {
  email: "By email",
  phone: "By phone",
  text: "By text",
  signed_document: "Signed RTR document",
  other: "Another way",
};

export const READINESS_LABELS: Record<ReadinessStatus, string> = {
  passed: "Every check passed",
  overridden: "Passed with an override",
  failed: "Checks failed",
  not_verified: "Not checked yet",
};

/** Apply accepts these (BS5 refuses the rest). */
export function canApply(readiness: Preparation["readiness"]): boolean {
  return readiness.status === "passed" || readiness.status === "overridden";
}

/** The key an override accepts for a check (apps/api/app/modules/preparation/checks.py). */
export function checkKey(check: Check): string {
  return `${check.name}: ${check.detail}`;
}

export function pairPath(jobId: string, candidateId: string): string {
  return `/jobs/${encodeURIComponent(jobId)}/candidates/${encodeURIComponent(candidateId)}`;
}

export function tailoredDownloadUrl(id: string, format: "docx" | "pdf"): string {
  return `/api/v1/tailored-resumes/${encodeURIComponent(id)}/download?format=${format}`;
}
