import { EXCLUSION_LABELS, type MatchRun, type Ranker, type RejectionReason, type SkillCoverage } from "@/lib/matching";
import type { BenchStatus, EmploymentType, JobStatus, RateUnit, RemoteType, TaxTerm, WorkAuthorization } from "@/lib/types";

// --- API types (apps/api/app/modules/hotlists/schemas.py) ------------------------------------

export type HotlistItemStatus = "new" | "shortlisted" | "rejected";
export type HotlistTrigger = "schedule" | "new_job" | "manual";

export interface HotlistRun {
  id: string;
  candidate_id: string;
  batch_id: string;
  status: MatchRun["status"];
  trigger: HotlistTrigger;
  ranker: Ranker | null;
  used_embeddings: boolean;
  jobs_total: number;
  eligible_count: number;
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

export interface HotlistJob {
  id: string;
  title: string | null;
  status: JobStatus;
  city: string | null;
  state: string | null;
  remote_type: RemoteType | null;
  employment_type: EmploymentType | null;
  bill_rate: string | null;
  pay_rate_min: string | null;
  pay_rate_max: string | null;
  rate_unit: RateUnit | null;
  work_auth_allowed: WorkAuthorization[];
  c2c_allowed: boolean | null;
  received_at: string;
  client: { id: string; name: string } | null;
  kind: "client_job_order" | "external_requirement";
  work_auth_blocked: WorkAuthorization[];
  tax_terms: TaxTerm[];
  posted_at: string | null;
  expires_at: string | null;
  posting_url: string | null;
  end_client: string | null;
  vendor: { id: string; company: string } | null;
}

export interface HotlistItem {
  id: string;
  candidate_id: string;
  job: HotlistJob;
  score: number;
  rank: number | null;
  scored_by: Ranker;
  rules_score: number;
  similarity: number | null;
  reasons: { summary: string; strengths: string[]; gaps: string[] };
  skill_coverage: SkillCoverage[];
  flags: string[];
  first_ranked_at: string;
  status: HotlistItemStatus;
  rejection_reason: RejectionReason | null;
  rejection_note: string | null;
  decided_by: { id: string; name: string } | null;
  decided_at: string | null;
  updated_at: string;
}

export type HotlistCounts = Record<HotlistItemStatus, number>;

export interface HotlistConsultant {
  id: string;
  full_name: string;
  title: string | null;
  city: string | null;
  state: string | null;
  work_authorization: WorkAuthorization | null;
  bench_status: BenchStatus | null;
  bench_since: string | null;
  days_on_bench: number | null;
  target_rate_min: string | null;
  target_rate_max: string | null;
  target_rate_unit: RateUnit | null;
  tax_terms_ok: TaxTerm[];
  remote_only: boolean;
  marketing_owner: { id: string; name: string } | null;
}

export interface Hotlist {
  consultant: HotlistConsultant;
  run: HotlistRun | null;
  stale: boolean;
  counts: HotlistCounts;
  items: HotlistItem[];
  total: number;
}

export interface HotlistSummary {
  consultant: HotlistConsultant;
  run: HotlistRun | null;
  counts: HotlistCounts;
  top: HotlistItem[];
}

export interface HotlistOverview {
  items: HotlistSummary[];
  total: number;
  refreshing: boolean;
}

// --- Views and labels ---------------------------------------------------------------------------

export const HOTLIST_VIEWS = [
  { id: "new", label: "New", statuses: ["new"] },
  { id: "shortlisted", label: "Shortlisted", statuses: ["shortlisted"] },
  { id: "rejected", label: "Not a fit", statuses: ["rejected"] },
] as const satisfies readonly { id: string; label: string; statuses: readonly HotlistItemStatus[] }[];
export type HotlistView = (typeof HOTLIST_VIEWS)[number]["id"];

export const HOTLIST_PAGE_SIZE = 25;

/** Where a hotlist item's job lives: a requirement's page, or a client job order's. */
export function jobHref(job: Pick<HotlistJob, "id" | "kind">): string {
  return job.kind === "external_requirement" ? `/requirements/${job.id}` : `/jobs/${job.id}`;
}

/** Who the job is for: the end client (a requirement), else the client. */
export function jobFor(job: HotlistJob): string | null {
  return job.end_client ?? job.client?.name ?? null;
}

/** "Ranked 15 of 212 open jobs that fit" */
export function hotlistRunSummary(run: HotlistRun): string {
  const jobs = run.eligible_count === 1 ? "job" : "jobs";
  return `Listed ${run.ranked_count} of ${run.eligible_count} open ${jobs} that fit (${run.jobs_total} open in all)`;
}

/** "41 visa not allowed, 3 turned down before" (the filters that removed any job). */
export function hotlistExclusions(run: HotlistRun): string | null {
  const parts = Object.entries(run.excluded)
    .filter(([, count]) => count > 0)
    .map(([reason, count]) => `${count} ${EXCLUSION_LABELS[reason] ?? reason}`);
  return parts.length ? parts.join(", ") : null;
}

export const TRIGGER_LABELS: Record<HotlistTrigger, string> = {
  schedule: "the morning run",
  new_job: "new jobs",
  manual: "a refresh",
};

export interface HotlistFilters {
  owner: string;
  q: string;
  page: number;
}

type SearchParams = Record<string, string | string[] | undefined>;

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

export function parseHotlistFilters(params: SearchParams): HotlistFilters {
  const page = Number.parseInt(first(params.page), 10);
  return { owner: first(params.owner).slice(0, 40), q: first(params.q).slice(0, 200), page: Number.isFinite(page) && page > 0 ? page : 1 };
}

export function hotlistQuery(filters: HotlistFilters): string {
  const query = new URLSearchParams({ limit: String(HOTLIST_PAGE_SIZE), offset: String((filters.page - 1) * HOTLIST_PAGE_SIZE) });
  if (filters.owner) query.set("owner", filters.owner);
  if (filters.q) query.set("q", filters.q);
  return query.toString();
}

export function hotlistsHref(filters: HotlistFilters, change: Partial<HotlistFilters> = {}): string {
  const next = { ...filters, ...change };
  const query = new URLSearchParams();
  if (next.owner) query.set("owner", next.owner);
  if (next.q) query.set("q", next.q);
  if (next.page > 1) query.set("page", String(next.page));
  const text = query.toString();
  return text ? `/bench/hotlists?${text}` : "/bench/hotlists";
}
