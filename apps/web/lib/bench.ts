import { formatRate } from "@/lib/candidates";
import type { BenchStatus, CandidateStatus, RateUnit, TaxTerm, WorkAuthorization } from "@/lib/types";

// --- API types (apps/api/app/modules/bench/schemas.py) ---------------------------------------

export interface BenchConsultant {
  id: string;
  full_name: string;
  title: string | null;
  city: string | null;
  state: string | null;
  skills: string[];
  years_experience: string | null;
  work_authorization: WorkAuthorization | null;
  visa_expiry: string | null;
  status: CandidateStatus;
  bench_status: BenchStatus;
  bench_since: string;
  days_on_bench: number | null;
  target_rate_min: string | null;
  target_rate_max: string | null;
  target_rate_unit: RateUnit | null;
  tax_terms_ok: TaxTerm[];
  relocation_ok: boolean | null;
  preferred_locations: string[];
  remote_only: boolean;
  marketing_owner: { id: string; name: string } | null;
  updated_at: string;
}

export interface BenchList {
  items: BenchConsultant[];
  total: number;
  counts: Record<BenchStatus, number>;
}

export type BenchAction = "add" | "remove" | "set_status" | "assign_owner";

export interface BenchActionResult {
  updated: number;
  unchanged: number;
  not_found: number;
}

// --- Labels -----------------------------------------------------------------------------------

export const BENCH_STATUS_LABELS: Record<BenchStatus, string> = {
  on_bench: "On bench",
  marketing: "Marketing",
  submitted: "Submitted",
  interviewing: "Interviewing",
  placed: "Placed",
  paused: "Paused",
};

export const TAX_TERM_LABELS: Record<TaxTerm, string> = { c2c: "C2C", w2: "W2", "1099": "1099" };

/** Visa expiry within this many days is flagged. */
export const VISA_WARNING_DAYS = 60;

const DAY_MS = 24 * 60 * 60 * 1000;

/** Days until a YYYY-MM-DD date (negative once it has passed), from today's UTC date. */
export function daysUntil(isoDate: string, now: number = Date.now()): number {
  const today = Date.UTC(new Date(now).getUTCFullYear(), new Date(now).getUTCMonth(), new Date(now).getUTCDate());
  return Math.round((Date.parse(`${isoDate}T00:00:00Z`) - today) / DAY_MS);
}

export function visaWarning(visaExpiry: string | null, now: number = Date.now()): string | null {
  if (!visaExpiry) return null;
  const days = daysUntil(visaExpiry, now);
  if (days < 0) return "Visa expired";
  if (days <= VISA_WARNING_DAYS) return `Visa expires in ${days} ${days === 1 ? "day" : "days"}`;
  return null;
}

export function daysOnBenchLabel(days: number | null): string {
  if (days === null) return "—";
  return days === 1 ? "1 day" : `${days} days`;
}

/** "$55–65/hr", "From $55/hr", "Up to $65/hr" or null. */
export function targetRate(item: Pick<BenchConsultant, "target_rate_min" | "target_rate_max" | "target_rate_unit">): string | null {
  const { target_rate_min: low, target_rate_max: high, target_rate_unit: unit } = item;
  if (!unit) return null;
  if (low && high) {
    const suffix = unit === "hour" ? "/hr" : "/yr";
    const plain = (value: string) => (formatRate(value, unit) ?? "").replace(suffix, "");
    return low === high ? formatRate(low, unit) : `${plain(low)}–${plain(high).replace("$", "")}${suffix}`;
  }
  if (low) return `From ${formatRate(low, unit)}`;
  if (high) return `Up to ${formatRate(high, unit)}`;
  return null;
}

// --- Filters (URL <-> API query) ---------------------------------------------------------------

export interface BenchFilters {
  q: string;
  status: string;
  visa: string;
  owner: string;
  taxTerm: string;
  remoteOnly: boolean;
  minDays: string;
  sort: string;
  page: number;
}

export const BENCH_PAGE_SIZE = 50;

type SearchParams = Record<string, string | string[] | undefined>;

function first(params: SearchParams, key: string): string {
  const value = params[key];
  return (Array.isArray(value) ? value[0] : value)?.trim() ?? "";
}

export function parseBenchFilters(params: SearchParams): BenchFilters {
  const page = Number.parseInt(first(params, "page"), 10);
  const minDays = first(params, "min_days");
  return {
    q: first(params, "q").slice(0, 200),
    status: first(params, "status") in BENCH_STATUS_LABELS ? first(params, "status") : "",
    visa: first(params, "visa"),
    owner: first(params, "owner").slice(0, 40),
    taxTerm: first(params, "tax_term") in TAX_TERM_LABELS ? first(params, "tax_term") : "",
    remoteOnly: first(params, "remote_only") === "true",
    minDays: /^\d{1,4}$/.test(minDays) ? minDays : "",
    sort: ["days", "name", "updated"].includes(first(params, "sort")) ? first(params, "sort") : "",
    page: Number.isFinite(page) && page > 1 ? page : 1,
  };
}

export function benchQuery(filters: BenchFilters): string {
  const query = new URLSearchParams();
  if (filters.q) query.set("q", filters.q);
  if (filters.status) query.set("status", filters.status);
  if (filters.visa) query.set("visa", filters.visa);
  if (filters.owner) query.set("owner", filters.owner);
  if (filters.taxTerm) query.set("tax_term", filters.taxTerm);
  if (filters.remoteOnly) query.set("remote_only", "true");
  if (filters.minDays) query.set("min_days", filters.minDays);
  if (filters.sort) query.set("sort", filters.sort);
  query.set("limit", String(BENCH_PAGE_SIZE));
  query.set("offset", String((filters.page - 1) * BENCH_PAGE_SIZE));
  return query.toString();
}

/** The page URL for these filters with one of them changed (e.g. a status tab). */
export function benchHref(filters: BenchFilters, change: Partial<BenchFilters> = {}): string {
  const next = { ...filters, page: 1, ...change };
  const query = new URLSearchParams();
  if (next.q) query.set("q", next.q);
  if (next.status) query.set("status", next.status);
  if (next.visa) query.set("visa", next.visa);
  if (next.owner) query.set("owner", next.owner);
  if (next.taxTerm) query.set("tax_term", next.taxTerm);
  if (next.remoteOnly) query.set("remote_only", "true");
  if (next.minDays) query.set("min_days", next.minDays);
  if (next.sort) query.set("sort", next.sort);
  if (next.page > 1) query.set("page", String(next.page));
  const search = query.toString();
  return search ? `/bench?${search}` : "/bench";
}

export function hasBenchFilters(filters: BenchFilters): boolean {
  return Boolean(filters.q || filters.status || filters.visa || filters.owner || filters.taxTerm || filters.remoteOnly || filters.minDays);
}
