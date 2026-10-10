import type { CandidateStatus, RateUnit, User, WorkAuthorization } from "@/lib/types";

// --- API types (the matching module; see apps/api/app/modules/matching/schemas.py) ---------

export type MatchStatus = "new" | "shortlisted" | "rejected" | "contacted" | "applied";
export type RunStatus = "queued" | "completed" | "failed";
export type Ranker = "ai" | "rules";
export type ContactChannel = "phone" | "email" | "sms" | "other";
/** How the candidate answered outreach about this job (C4). */
export type MatchResponse = "interested" | "not_interested" | "question" | "wrong_number" | "opt_out";
export type RejectionReason =
  | "missing_skills"
  | "not_enough_experience"
  | "rate_too_high"
  | "location"
  | "work_authorization"
  | "not_available"
  | "not_interested"
  | "other";

export interface MatchRun {
  id: string;
  job_id: string;
  status: RunStatus;
  trigger: "activation" | "reactivation" | "manual";
  ranker: Ranker | null;
  used_embeddings: boolean;
  candidates_total: number;
  eligible_count: number;
  retrieved_count: number;
  ranked_count: number;
  excluded: Record<string, number>;
  timings: Record<string, number>;
  warning: string | null;
  error: string | null;
  prompt_id: string | null;
  model: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface MatchCandidate {
  id: string;
  full_name: string;
  title: string | null;
  city: string | null;
  state: string | null;
  years_experience: string | null;
  work_authorization: WorkAuthorization | null;
  rate_expectation: string | null;
  rate_unit: RateUnit | null;
  status: CandidateStatus;
  email: string | null;
  phone: string | null;
  email_opt_out: boolean;
  sms_opt_in: boolean;
  last_contacted_at: string | null;
}

export interface SkillCoverage {
  skill: string;
  kind: "must" | "nice";
  found: boolean;
  evidence: "skills" | "resume" | null;
}

export interface Match {
  id: string;
  job_id: string;
  candidate: MatchCandidate;
  score: number;
  rank: number | null;
  scored_by: Ranker;
  rules_score: number;
  similarity: number | null;
  reasons: { summary: string; strengths: string[]; gaps: string[] };
  skill_coverage: SkillCoverage[];
  flags: string[];
  status: MatchStatus;
  rejection_reason: RejectionReason | null;
  rejection_note: string | null;
  decided_by: Pick<User, "id" | "name"> | null;
  decided_at: string | null;
  contacted_at: string | null;
  contact_channel: ContactChannel | null;
  response: MatchResponse | null;
  responded_at: string | null;
  updated_at: string;
  /** Why the candidate is flagged as a ghosting risk for this job (C9), or null. */
  ghosting_risk?: string | null;
}

export interface MatchList {
  run: MatchRun | null;
  stale: boolean;
  counts: Record<MatchStatus, number>;
  items: Match[];
  total: number;
}

// --- Labels -----------------------------------------------------------------------------------

export const MATCH_STATUS_LABELS: Record<MatchStatus, string> = {
  new: "New",
  shortlisted: "Shortlisted",
  contacted: "Contacted",
  rejected: "Rejected",
  applied: "Applied",
};

export const REJECTION_LABELS: Record<RejectionReason, string> = {
  missing_skills: "Missing required skills",
  not_enough_experience: "Not enough experience",
  rate_too_high: "Rate too high",
  location: "Location doesn't work",
  work_authorization: "Work authorization",
  not_available: "Not available",
  not_interested: "Not interested",
  other: "Other",
};

export const CHANNEL_LABELS: Record<ContactChannel, string> = {
  phone: "by phone",
  email: "by email",
  sms: "by text",
  other: "another way",
};

export const FLAG_LABELS: Record<string, string> = {
  work_authorization_unknown: "Confirm work authorization",
  location_unknown: "Confirm location",
  rate_above_max: "Rate above the max",
  // The bench filters (apps/api/app/modules/matching/fit.py).
  tax_terms_unknown: "Confirm tax terms",
  remote_unknown: "Confirm remote",
  relocation: "Would relocate",
};

export const EXCLUSION_LABELS: Record<string, string> = {
  status: "not active",
  opted_out: "opted out of contact",
  work_authorization: "work authorization not allowed",
  location: "outside the job's area",
  rate: "rate above the ceiling",
  // The bench filters (requirement matching and hotlists).
  bench_status: "not being marketed",
  visa: "visa not allowed",
  tax_terms: "tax terms don't fit",
  open: "no longer open",
  submitted: "already sent to this end client",
  decided: "turned down before",
};

/** Views of the Matches tab. "open" is everyone not rejected. */
export const MATCH_VIEWS = [
  { id: "open", label: "Ranked", statuses: ["new", "shortlisted", "contacted"] },
  { id: "shortlisted", label: "Shortlisted", statuses: ["shortlisted"] },
  { id: "contacted", label: "Contacted", statuses: ["contacted"] },
  { id: "rejected", label: "Rejected", statuses: ["rejected"] },
] as const satisfies readonly { id: string; label: string; statuses: readonly MatchStatus[] }[];
export type MatchView = (typeof MATCH_VIEWS)[number]["id"];

/** A requirement's views (BS3/BS5): Apply replaces Contact now, and applied consultants move
 * out of Ranked into Applied. */
export const REQUIREMENT_VIEWS = [
  { id: "open", label: "Ranked", statuses: ["new", "shortlisted"] },
  { id: "shortlisted", label: "Shortlisted", statuses: ["shortlisted"] },
  { id: "applied", label: "Applied", statuses: ["applied"] },
  { id: "rejected", label: "Rejected", statuses: ["rejected"] },
] as const satisfies readonly { id: string; label: string; statuses: readonly MatchStatus[] }[];
export type RequirementView = (typeof REQUIREMENT_VIEWS)[number]["id"];

export type MatchesMode = "job" | "requirement";

export function matchViews(mode: MatchesMode): readonly { id: string; label: string; statuses: readonly MatchStatus[] }[] {
  return mode === "requirement" ? REQUIREMENT_VIEWS : MATCH_VIEWS;
}

export function viewCount(view: { statuses: readonly MatchStatus[] }, counts: Record<MatchStatus, number>): number {
  return view.statuses.reduce((sum, status) => sum + (counts[status] ?? 0), 0);
}

export function scoreTone(score: number): "strong" | "fair" | "weak" {
  if (score >= 75) return "strong";
  if (score >= 55) return "fair";
  return "weak";
}

function seconds(ms: number | undefined): string | null {
  return typeof ms === "number" ? `${(ms / 1000).toFixed(1)} s` : null;
}

/** "Ranked 20 of 184 eligible candidates in 6.2 s" */
export function runSummary(run: MatchRun, mode: MatchesMode = "job"): string {
  const time = seconds(run.timings.total);
  const people = mode === "requirement" ? (run.eligible_count === 1 ? "consultant" : "consultants") : run.eligible_count === 1 ? "candidate" : "candidates";
  return `Ranked ${run.ranked_count} of ${run.eligible_count} eligible ${people}${time ? ` in ${time}` : ""}`;
}

/** "41 outside the job's area, 3 rate above the ceiling" (the filters that removed anyone). */
export function exclusionSummary(run: MatchRun): string | null {
  const parts = Object.entries(run.excluded)
    .filter(([, count]) => count > 0)
    .map(([reason, count]) => `${count} ${EXCLUSION_LABELS[reason] ?? reason}`);
  return parts.length ? parts.join(", ") : null;
}

export function decisionLabel(match: Match): string | null {
  if (match.status === "rejected" && match.rejection_reason) {
    const reason = REJECTION_LABELS[match.rejection_reason];
    return match.rejection_note ? `${reason}: ${match.rejection_note}` : reason;
  }
  if (match.status === "contacted" && match.contact_channel) return `Contacted ${CHANNEL_LABELS[match.contact_channel]}`;
  if (match.status === "applied") return "Applied: follow it up in Submissions";
  return null;
}
