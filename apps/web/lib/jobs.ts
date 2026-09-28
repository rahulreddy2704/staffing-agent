import type { EmploymentType, JobDetail, JobListItem, JobPriority, JobStatus, RemoteType } from "@/lib/types";

export const JOB_STATUS_LABELS: Record<JobStatus, string> = {
  draft: "Draft",
  active: "Active",
  on_hold: "On hold",
  filled: "Filled",
  closed: "Closed",
};

export const PRIORITY_LABELS: Record<JobPriority, string> = {
  urgent: "Urgent",
  high: "High",
  normal: "Normal",
  low: "Low",
};

export const REMOTE_LABELS: Record<RemoteType, string> = {
  onsite: "Onsite",
  hybrid: "Hybrid",
  remote: "Remote",
};

export const EMPLOYMENT_LABELS: Record<EmploymentType, string> = {
  contract: "Contract",
  contract_to_hire: "Contract to hire",
  direct_hire: "Direct hire",
};

/** Status changes a recruiter can make from each status (draft -> active is "Activate"). */
export const NEXT_STATUSES: Record<JobStatus, { status: JobStatus; label: string }[]> = {
  draft: [{ status: "closed", label: "Discard draft" }],
  active: [
    { status: "on_hold", label: "Put on hold" },
    { status: "filled", label: "Mark as filled" },
    { status: "closed", label: "Close" },
  ],
  on_hold: [
    { status: "active", label: "Reactivate" },
    { status: "filled", label: "Mark as filled" },
    { status: "closed", label: "Close" },
  ],
  filled: [],
  closed: [],
};

export function jobTitle(job: Pick<JobListItem, "title" | "parse_status">): string {
  if (job.title) return job.title;
  return job.parse_status === "queued" ? "Reading job order…" : "Untitled job order";
}

export function jobLocation(job: Pick<JobListItem, "city" | "state" | "remote_type">): string {
  const place = [job.city, job.state].filter(Boolean).join(", ");
  const kind = job.remote_type ? REMOTE_LABELS[job.remote_type] : null;
  if (job.remote_type === "remote") return place ? `Remote (${place})` : "Remote";
  return [place, kind].filter(Boolean).join(" · ") || "Location not set";
}

function money(value: string, unit: "hour" | "year" | null): string {
  const amount = Number(value);
  const text = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: amount % 1 === 0 ? 0 : 2,
  }).format(amount);
  return unit === "year" ? text : `${text}/hr`;
}

export function payRange(job: Pick<JobDetail, "pay_rate_min" | "pay_rate_max" | "rate_unit">): string | null {
  const { pay_rate_min: low, pay_rate_max: high, rate_unit: unit } = job;
  if (low && high) return `${money(low, unit)} – ${money(high, unit)}`;
  if (high) return `Up to ${money(high, unit)}`;
  if (low) return `From ${money(low, unit)}`;
  return null;
}

export function billRate(job: Pick<JobDetail, "bill_rate" | "rate_unit">): string | null {
  return job.bill_rate ? money(job.bill_rate, job.rate_unit) : null;
}

// --- List filters (URL <-> API query) ---------------------------------------------------------

export interface JobFilters {
  q: string;
  status: string;
  priority: string;
  owner: string;
  sort: string;
  page: number;
}

export const JOB_PAGE_SIZE = 25;

type SearchParams = Record<string, string | string[] | undefined>;

function first(params: SearchParams, key: string): string {
  const value = params[key];
  return (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
}

export function parseJobFilters(params: SearchParams): JobFilters {
  const page = Number.parseInt(first(params, "page"), 10);
  const status = first(params, "status");
  return {
    q: first(params, "q").slice(0, 200),
    // Open jobs by default: drafts, active and on hold.
    status: status === "all" || status in JOB_STATUS_LABELS ? status : "",
    priority: first(params, "priority") in PRIORITY_LABELS ? first(params, "priority") : "",
    owner: ["me", "unassigned"].includes(first(params, "owner")) ? first(params, "owner") : "",
    sort: ["received", "priority", "updated"].includes(first(params, "sort")) ? first(params, "sort") : "",
    page: Number.isFinite(page) && page > 1 ? page : 1,
  };
}

export function jobQuery(filters: JobFilters): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  if (filters.status === "") for (const status of ["draft", "active", "on_hold"]) query.append("status", status);
  else if (filters.status !== "all") query.set("status", filters.status);
  if (filters.priority) query.set("priority", filters.priority);
  if (filters.owner) query.set("owner", filters.owner);
  if (filters.sort) query.set("sort", filters.sort);
  query.set("limit", String(JOB_PAGE_SIZE));
  query.set("offset", String((filters.page - 1) * JOB_PAGE_SIZE));
  return query.toString();
}

export function jobsHref(filters: JobFilters, page: number): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  if (filters.status) query.set("status", filters.status);
  if (filters.priority) query.set("priority", filters.priority);
  if (filters.owner) query.set("owner", filters.owner);
  if (filters.sort) query.set("sort", filters.sort);
  if (page > 1) query.set("page", String(page));
  const search = query.toString();
  return search ? `/jobs?${search}` : "/jobs";
}

export function hasJobFilters(filters: JobFilters): boolean {
  return Boolean(filters.q || filters.status || filters.priority || filters.owner);
}
