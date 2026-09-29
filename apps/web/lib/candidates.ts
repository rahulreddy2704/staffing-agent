import type {
  CandidateListItem,
  CandidateStatus,
  ImportStatus,
  MatchReason,
  RateUnit,
  ResumeStatus,
  WorkAuthorization,
} from "@/lib/types";

export const WORK_AUTHORIZATION_LABELS: Record<WorkAuthorization, string> = {
  us_citizen: "US citizen",
  green_card: "Green card",
  gc_ead: "GC EAD",
  h1b: "H-1B",
  h4_ead: "H4 EAD",
  l2_ead: "L2 EAD",
  opt_ead: "OPT EAD",
  stem_opt_ead: "STEM OPT EAD",
  cpt: "CPT",
  tn: "TN",
  other: "Other",
};

export const STATUS_LABELS: Record<CandidateStatus, string> = {
  active: "Active",
  placed: "Placed",
  inactive: "Inactive",
  do_not_use: "Do not use",
};

export const RESUME_STATUS_LABELS: Record<ResumeStatus, string> = {
  queued: "Parsing",
  parsed: "Parsed",
  failed: "Failed",
  duplicate: "Already on file",
};

export const MATCH_REASON_LABELS: Record<MatchReason, string> = {
  email: "same email",
  phone: "same phone",
  linkedin: "same LinkedIn profile",
  name: "same name and location or employer",
  uploaded_to_candidate: "uploaded to this candidate",
};

export const IMPORT_STATUS_LABELS: Record<ImportStatus, string> = {
  pending_mapping: "Needs column mapping",
  queued: "Waiting",
  processing: "Importing",
  completed: "Completed",
  failed: "Failed",
};

/** Candidate fields as people read them, for activity labels and "edited" hints. */
export const FIELD_LABELS: Record<string, string> = {
  full_name: "name",
  emails: "emails",
  phones: "phone numbers",
  linkedin_url: "LinkedIn URL",
  title: "title",
  summary: "summary",
  city: "city",
  state: "state",
  country: "country",
  work_authorization: "work authorization",
  skills: "skills",
  years_experience: "years of experience",
  rate_expectation: "rate",
  availability: "availability",
  status: "status",
  source_detail: "source",
  sms_opt_in: "SMS consent",
  email_opt_out: "email opt-out",
  last_contacted_at: "last contacted date",
  bench_since: "bench start date",
  visa_expiry: "visa expiry",
  target_rate_min: "minimum target rate",
  target_rate_max: "maximum target rate",
  target_rate_unit: "target rate unit",
  tax_terms_ok: "tax terms",
  relocation_ok: "relocation",
  preferred_locations: "preferred locations",
  remote_only: "remote only",
  marketing_owner_user_id: "marketing owner",
};

export function fieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? field.replace(/_/g, " ");
}

export function workAuthorizationLabel(value: string | null): string | null {
  return value ? (WORK_AUTHORIZATION_LABELS[value as WorkAuthorization] ?? value) : null;
}

export function formatLocation(candidate: Pick<CandidateListItem, "city" | "state" | "country">): string | null {
  const place = [candidate.city, candidate.state].filter(Boolean).join(", ");
  if (candidate.country && candidate.country !== "US") return place ? `${place}, ${candidate.country}` : candidate.country;
  return place || null;
}

export function formatRate(amount: string | null, unit: RateUnit | null): string | null {
  if (amount === null || unit === null) return null;
  const value = Number(amount);
  const money = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: value % 1 === 0 ? 0 : 2,
  }).format(value);
  return unit === "hour" ? `${money}/hr` : `${money}/yr`;
}

export function formatYears(years: string | null): string | null {
  if (years === null) return null;
  const value = Number(years);
  return `${value % 1 === 0 ? value.toFixed(0) : value.toFixed(1)} yrs`;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** "(512) 555-0142" for US numbers stored as E.164; others as stored. */
export function formatPhone(phone: string): string {
  const match = /^\+1(\d{3})(\d{3})(\d{4})$/.exec(phone);
  return match ? `(${match[1]}) ${match[2]}-${match[3]}` : phone;
}

// --- List filters (URL <-> API query) ---------------------------------------------------------

export type ContactedFilter = "" | "30d" | "90d" | "never";

export interface CandidateFilters {
  q: string;
  skills: string;
  location: string;
  workAuthorization: string;
  status: string;
  contacted: ContactedFilter;
  sort: string;
  page: number;
}

export const PAGE_SIZE = 25;

type SearchParams = Record<string, string | string[] | undefined>;

function first(params: SearchParams, key: string): string {
  const value = params[key];
  return (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
}

export function parseFilters(params: SearchParams): CandidateFilters {
  const contacted = first(params, "contacted");
  const page = Number.parseInt(first(params, "page"), 10);
  return {
    q: first(params, "q").slice(0, 200),
    skills: first(params, "skills").slice(0, 300),
    location: first(params, "location").slice(0, 200),
    workAuthorization: first(params, "work_authorization") in WORK_AUTHORIZATION_LABELS ? first(params, "work_authorization") : "",
    status: first(params, "status") in STATUS_LABELS ? first(params, "status") : "",
    contacted: (["30d", "90d", "never"] as const).find((value) => value === contacted) ?? "",
    sort: ["relevance", "updated", "name"].includes(first(params, "sort")) ? first(params, "sort") : "",
    page: Number.isFinite(page) && page > 1 ? page : 1,
  };
}

export function hasFilters(filters: CandidateFilters): boolean {
  return Boolean(
    filters.q || filters.skills || filters.location || filters.workAuthorization || filters.status || filters.contacted,
  );
}

export function splitSkills(value: string): string[] {
  return value
    .split(/[,;]/)
    .map((skill) => skill.trim())
    .filter(Boolean)
    .slice(0, 20);
}

const DAY_MS = 24 * 60 * 60 * 1000;

/** The API query string for a filter state. `now` is injectable for tests. */
export function candidateQuery(filters: CandidateFilters, now: number = Date.now()): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  for (const skill of splitSkills(filters.skills)) query.append("skills", skill);
  if (filters.location) query.set("location", filters.location);
  if (filters.workAuthorization) query.set("work_authorization", filters.workAuthorization);
  if (filters.status) query.set("status", filters.status);
  if (filters.contacted === "30d") query.set("contacted_since", new Date(now - 30 * DAY_MS).toISOString());
  if (filters.contacted === "90d") query.set("not_contacted_since", new Date(now - 90 * DAY_MS).toISOString());
  if (filters.contacted === "never") query.set("never_contacted", "true");
  if (filters.sort) query.set("sort", filters.sort);
  query.set("limit", String(PAGE_SIZE));
  query.set("offset", String((filters.page - 1) * PAGE_SIZE));
  return query.toString();
}

/** The page URL for a filter state (for links such as pagination). */
export function candidatesHref(filters: CandidateFilters, page: number): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  if (filters.skills) query.set("skills", filters.skills);
  if (filters.location) query.set("location", filters.location);
  if (filters.workAuthorization) query.set("work_authorization", filters.workAuthorization);
  if (filters.status) query.set("status", filters.status);
  if (filters.contacted) query.set("contacted", filters.contacted);
  if (filters.sort) query.set("sort", filters.sort);
  if (page > 1) query.set("page", String(page));
  const search = query.toString();
  return search ? `/candidates?${search}` : "/candidates";
}
