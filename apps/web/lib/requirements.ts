import { TAX_TERM_LABELS } from "@/lib/bench";
import { WORK_AUTHORIZATION_LABELS } from "@/lib/candidates";
import { REMOTE_LABELS } from "@/lib/jobs";
import type {
  EmploymentType,
  JobSource,
  JobStatus,
  JobParseStatus,
  RateUnit,
  RemoteType,
  TaxTerm,
  WorkAuthorization,
} from "@/lib/types";

// --- API types (apps/api/app/modules/requirements/schemas.py, vendors/schemas.py) -----------

export type ApplyMethod = "email" | "portal" | "easy_apply" | "unknown";
export type C2CMode = "only" | "include_unknown" | "all";

export interface VendorRef {
  id: string;
  company: string;
  domain: string | null;
  tier: number | null;
}

/** The requirement source it was fetched from (Settings → Requirement sources). */
export interface SourceRef {
  id: string;
  name: string;
  adapter: string;
}

export interface Requirement {
  id: string;
  title: string | null;
  status: JobStatus;
  source: JobSource;
  parse_status: JobParseStatus | null;
  city: string | null;
  state: string | null;
  remote_type: RemoteType | null;
  employment_type: EmploymentType | null;
  duration_text: string | null;
  must_have_skills: string[];
  bill_rate: string | null;
  pay_rate_min: string | null;
  pay_rate_max: string | null;
  rate_unit: RateUnit | null;
  c2c_allowed: boolean | null;
  c2c_confidence: string | null;
  tax_terms: TaxTerm[];
  work_auth_allowed: WorkAuthorization[];
  work_auth_blocked: WorkAuthorization[];
  third_party_ok: boolean | null;
  end_client: string | null;
  vendor: VendorRef | null;
  origin: SourceRef | null;
  vendor_contact_email: string | null;
  vendor_contact_name: string | null;
  apply_method: ApplyMethod | null;
  posting_url: string | null;
  posted_at: string | null;
  received_at: string;
  expires_at: string | null;
  dedupe_group_id: string | null;
}

export interface Evidence {
  field: "tax_terms" | "work_auth_allowed" | "work_auth_blocked" | "third_party_ok";
  text: string;
}

export interface RequirementDetail extends Requirement {
  nice_to_have_skills: string[];
  min_years_experience: string | null;
  interview_process: string | null;
  description_raw: string | null;
  parse_error: string | null;
  external_id: string | null;
  classification: { version?: string; evidence?: Evidence[] };
  edited_fields: string[];
  is_open: boolean;
  also_posted_by: Requirement[];
}

export interface RequirementGroup {
  group_id: string;
  items: Requirement[];
}

export interface RequirementFeed {
  groups: RequirementGroup[];
  total: number;
}

// --- Labels -----------------------------------------------------------------------------------

export const APPLY_METHOD_LABELS: Record<ApplyMethod, string> = {
  email: "Email the vendor",
  portal: "Apply on the vendor's site",
  easy_apply: "Easy Apply",
  unknown: "Not stated",
};

export const C2C_MODE_LABELS: Record<C2CMode, string> = {
  only: "C2C only",
  include_unknown: "C2C or not stated",
  all: "All tax terms",
};

export const EVIDENCE_LABELS: Record<Evidence["field"], string> = {
  tax_terms: "Tax terms",
  work_auth_allowed: "Visas accepted",
  work_auth_blocked: "Visas refused",
  third_party_ok: "Third parties",
};

export const POSTED_WITHIN = [1, 3, 7, 14] as const;

export function requirementTitle(item: Pick<Requirement, "title" | "parse_status">): string {
  if (item.title) return item.title;
  return item.parse_status === "queued" ? "Reading requirement…" : "Untitled requirement";
}

/** "C2C", "No C2C" or "C2C not stated". */
export function c2cLabel(value: boolean | null): string {
  if (value === true) return "C2C";
  if (value === false) return "No C2C";
  return "C2C not stated";
}

export function taxTermsLabel(terms: TaxTerm[]): string | null {
  return terms.length ? terms.map((term) => TAX_TERM_LABELS[term]).join(" / ") : null;
}

export function visaList(values: WorkAuthorization[]): string {
  return values.map((value) => WORK_AUTHORIZATION_LABELS[value] ?? value).join(", ");
}

/** "USC, GC only", "No H1B", both, or null when the posting doesn't restrict visas. */
export function visaSummary(item: Pick<Requirement, "work_auth_allowed" | "work_auth_blocked">): string | null {
  const parts = [];
  if (item.work_auth_allowed.length) parts.push(`${visaList(item.work_auth_allowed)} only`);
  if (item.work_auth_blocked.length) parts.push(`No ${visaList(item.work_auth_blocked)}`);
  return parts.length ? parts.join(" · ") : null;
}

function money(value: string, unit: RateUnit | null): string {
  const amount = Number(value);
  const text = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: amount % 1 === 0 ? 0 : 2,
  }).format(amount);
  return unit === "year" ? `${text}/yr` : `${text}/hr`;
}

/** The rate the posting offers (vendors state one rate; C2 may have read it as bill or pay). */
export function requirementRate(item: Pick<Requirement, "bill_rate" | "pay_rate_min" | "pay_rate_max" | "rate_unit">): string | null {
  const { bill_rate: bill, pay_rate_min: low, pay_rate_max: high, rate_unit: unit } = item;
  if (bill) return money(bill, unit);
  if (low && high && low !== high) return `${money(low, unit).replace(/\/(hr|yr)$/, "")} – ${money(high, unit)}`;
  if (high || low) return money((high ?? low) as string, unit);
  return null;
}

export function requirementLocation(item: Pick<Requirement, "city" | "state" | "remote_type">): string {
  const place = [item.city, item.state].filter(Boolean).join(", ");
  if (item.remote_type === "remote") return place ? `Remote (${place})` : "Remote";
  const kind = item.remote_type ? REMOTE_LABELS[item.remote_type] : null;
  return [place, kind].filter(Boolean).join(" · ") || "Location not stated";
}

// --- Filters (URL <-> API query) ---------------------------------------------------------------

export interface RequirementFilters {
  q: string;
  c2c: C2CMode;
  skills: string;
  visa: string;
  rateMin: string;
  location: string;
  remote: string;
  postedWithin: string;
  vendorId: string;
  sourceId: string;
  includeExpired: boolean;
  page: number;
}

export const REQUIREMENT_PAGE_SIZE = 25;

type SearchParams = Record<string, string | string[] | undefined>;

function first(params: SearchParams, key: string): string {
  const value = params[key];
  return (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function parseRequirementFilters(params: SearchParams): RequirementFilters {
  const page = Number.parseInt(first(params, "page"), 10);
  const c2c = first(params, "c2c");
  const rate = first(params, "rate_min");
  const within = first(params, "posted_within_days");
  const vendor = first(params, "vendor_id");
  const source = first(params, "source_id");
  return {
    q: first(params, "q").slice(0, 200),
    c2c: c2c in C2C_MODE_LABELS ? (c2c as C2CMode) : "only",
    skills: first(params, "skills").slice(0, 300),
    visa: first(params, "visa") in WORK_AUTHORIZATION_LABELS ? first(params, "visa") : "",
    rateMin: /^\d{1,4}$/.test(rate) ? rate : "",
    location: first(params, "location").slice(0, 100),
    remote: first(params, "remote") in REMOTE_LABELS ? first(params, "remote") : "",
    postedWithin: POSTED_WITHIN.map(String).includes(within) ? within : "",
    vendorId: UUID.test(vendor) ? vendor : "",
    sourceId: UUID.test(source) ? source : "",
    includeExpired: first(params, "include_expired") === "true",
    page: Number.isFinite(page) && page > 1 ? page : 1,
  };
}

/** "Java, AWS; Kafka" -> ["Java", "AWS", "Kafka"] (at most 10). */
export function skillList(value: string): string[] {
  return value
    .split(/[,;]/)
    .map((skill) => skill.trim())
    .filter(Boolean)
    .slice(0, 10);
}

export function requirementQuery(filters: RequirementFilters): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  query.set("c2c", filters.c2c);
  for (const skill of skillList(filters.skills)) query.append("skill", skill);
  if (filters.visa) query.set("visa", filters.visa);
  if (filters.rateMin) query.set("rate_min", filters.rateMin);
  if (filters.location) query.set("location", filters.location);
  if (filters.remote) query.set("remote", filters.remote);
  if (filters.postedWithin) query.set("posted_within_days", filters.postedWithin);
  if (filters.vendorId) query.set("vendor_id", filters.vendorId);
  if (filters.sourceId) query.set("source_id", filters.sourceId);
  if (filters.includeExpired) query.set("include_expired", "true");
  query.set("limit", String(REQUIREMENT_PAGE_SIZE));
  query.set("offset", String((filters.page - 1) * REQUIREMENT_PAGE_SIZE));
  return query.toString();
}

export function requirementsHref(filters: RequirementFilters, change: Partial<RequirementFilters> = {}): string {
  const next = { ...filters, page: 1, ...change };
  const query = new URLSearchParams();
  if (next.q) query.set("q", next.q);
  if (next.c2c !== "only") query.set("c2c", next.c2c);
  if (next.skills) query.set("skills", next.skills);
  if (next.visa) query.set("visa", next.visa);
  if (next.rateMin) query.set("rate_min", next.rateMin);
  if (next.location) query.set("location", next.location);
  if (next.remote) query.set("remote", next.remote);
  if (next.postedWithin) query.set("posted_within_days", next.postedWithin);
  if (next.vendorId) query.set("vendor_id", next.vendorId);
  if (next.sourceId) query.set("source_id", next.sourceId);
  if (next.includeExpired) query.set("include_expired", "true");
  if (next.page > 1) query.set("page", String(next.page));
  const search = query.toString();
  return search ? `/requirements?${search}` : "/requirements";
}

export function hasRequirementFilters(filters: RequirementFilters): boolean {
  return Boolean(
    filters.q ||
      filters.c2c !== "only" ||
      filters.skills ||
      filters.visa ||
      filters.rateMin ||
      filters.location ||
      filters.remote ||
      filters.postedWithin ||
      filters.vendorId ||
      filters.sourceId ||
      filters.includeExpired,
  );
}
