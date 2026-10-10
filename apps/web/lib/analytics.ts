// --- API types (apps/api/app/modules/analytics/schemas.py) ----------------------------------------

export interface Stage {
  key: string;
  label: string;
  count: number;
  /** This stage over the one before it; null when the one before is empty. */
  of_previous: number | null;
}

export interface WeekPoint {
  week: string;
  submittals: number;
  median_seconds: number | null;
}

export interface TimeToSubmit {
  count: number;
  median_seconds: number | null;
  average_seconds: number | null;
  fastest_seconds: number | null;
  slowest_seconds: number | null;
  within_30_minutes: number;
  weekly: WeekPoint[];
}

export interface RecruiterWeeks {
  id: string | null;
  name: string;
  weeks: number[];
  total: number;
}

export interface RateRow {
  key: string;
  label: string;
  channel: string | null;
  contacted: number;
  replied: number;
  rate: number | null;
}

export interface UnsubmittedJob {
  id: string;
  title: string | null;
  client: string | null;
  owner_id: string | null;
  owner: string | null;
  status: string;
  received_at: string;
  hours_open: number;
  pending_submittals: number;
}

export interface WorkDoneRow {
  user_id: string;
  name: string;
  messages: number;
  matches_reviewed: number;
  submittals_made: number;
  submittals_approved: number;
  total: number;
}

export interface Person {
  id: string;
  name: string;
}

export interface JobOption {
  id: string;
  title: string | null;
  client: string | null;
}

export interface Options {
  recruiters: Person[];
  clients: Person[];
  jobs: JobOption[];
}

export interface RangeOut {
  start: string;
  end: string;
  recruiter_id: string | null;
  client_id: string | null;
  job_id: string | null;
}

export interface AgencyDashboard {
  generated_at: string;
  range: RangeOut;
  funnel: Stage[];
  time_to_submit: TimeToSubmit;
  submittals_by_recruiter: { weeks: string[]; rows: RecruiterWeeks[] };
  response_by_channel: RateRow[];
  response_by_template: RateRow[];
  jobs_without_submittal: { total: number; items: UnsubmittedJob[] };
  work_done: WorkDoneRow[];
  options: Options;
}

export interface MyJob {
  id: string;
  title: string | null;
  client: string | null;
  status: string;
  received_at: string;
  hours_open: number;
  stages: Record<string, number>;
  matches_to_review: number;
  pending_submittals: number;
}

export interface QueueSubmittal {
  id: string;
  candidate: string;
  job_id: string;
  job_title: string | null;
  client: string | null;
  waiting_since: string;
}

export interface QueueReply {
  thread_id: string;
  candidate: string | null;
  channel: string;
  job_id: string | null;
  job_title: string | null;
  label: string | null;
  last_inbound_at: string | null;
}

export interface QueueMatch {
  job_id: string;
  job_title: string | null;
  client: string | null;
  to_review: number;
  best_score: number;
}

export interface MyView {
  generated_at: string;
  recruiter: Person;
  range: RangeOut;
  jobs: MyJob[];
  queue: {
    submittals: { total: number; items: QueueSubmittal[] };
    replies: { total: number; items: QueueReply[] };
    matches: { total: number; items: QueueMatch[] };
  };
  funnel: Stage[];
  time_to_submit: TimeToSubmit;
  response_by_channel: RateRow[];
  work_done: WorkDoneRow[];
  options: Options;
}

// --- Filters ------------------------------------------------------------------------------------

export type View = "agency" | "me";

export interface Filters {
  view: View;
  from: string;
  to: string;
  recruiter: string;
  client: string;
  job: string;
}

type SearchParams = Record<string, string | string[] | undefined>;

const DAY = 24 * 60 * 60 * 1000;
const MAX_DAYS = 366;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const EARLIEST = Date.parse("2000-01-01T00:00:00Z");
const LATEST = Date.parse("2100-12-31T00:00:00Z");
const ID = /^[0-9a-f-]{36}$/i;

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

function isoDay(time: number): string {
  return new Date(time).toISOString().slice(0, 10);
}

function validDay(value: string): number | null {
  if (!DATE.test(value)) return null;
  const time = Date.parse(`${value}T00:00:00Z`);
  // The API refuses dates outside 2000 to 2100 (and the far ones overflow).
  return Number.isNaN(time) || time < EARLIEST || time > LATEST ? null : time;
}

/** Days are UTC. An unreadable, reversed or oversized range falls back to what the API defaults to. */
export function parseFilters(params: SearchParams): Filters {
  const from = validDay(first(params.from));
  const to = validDay(first(params.to));
  const usable = from !== null && to !== null && from <= to && (to - from) / DAY < MAX_DAYS;
  const pick = (name: string) => (ID.test(first(params[name])) ? first(params[name]) : "");
  return {
    view: first(params.view) === "me" ? "me" : "agency",
    from: usable ? isoDay(from) : "",
    to: usable ? isoDay(to) : "",
    recruiter: pick("recruiter"),
    client: pick("client"),
    job: pick("job"),
  };
}

/** The API's query string for the filters (it defaults the range to the last 30 days). */
export function apiQuery(filters: Filters, extra: Record<string, string> = {}): string {
  const query = new URLSearchParams(extra);
  if (filters.from) query.set("from", filters.from);
  if (filters.to) query.set("to", filters.to);
  if (filters.recruiter) query.set("recruiter_id", filters.recruiter);
  if (filters.client) query.set("client_id", filters.client);
  if (filters.job) query.set("job_id", filters.job);
  return query.toString();
}

/** A link to this page with some filters changed ("" removes one). */
export function pageHref(filters: Filters, patch: Partial<Filters> = {}): string {
  const next = { ...filters, ...patch };
  const query = new URLSearchParams();
  if (next.view === "me") query.set("view", "me");
  for (const name of ["from", "to", "recruiter", "client", "job"] as const) {
    if (next[name]) query.set(name, next[name]);
  }
  const text = query.toString();
  return text ? `/analytics?${text}` : "/analytics";
}

export function exportHref(filters: Filters, table: string, view: View): string {
  return `/api/v1/analytics/export.csv?${apiQuery(filters, { table, view })}`;
}

/** The last `days` days, today included, as from/to filters. */
export function lastDays(days: number, now: number = Date.now()): Pick<Filters, "from" | "to"> {
  return { from: isoDay(now - (days - 1) * DAY), to: isoDay(now) };
}

// --- Formatting ---------------------------------------------------------------------------------

export function percent(value: number | null): string {
  return value === null ? "—" : `${Math.round(value * 100)}%`;
}

/** "45m", "3h 20m", "2d 5h": seconds as people say it. */
export function duration(seconds: number | null): string {
  if (seconds === null) return "—";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

export function openFor(hours: number): string {
  return hours < 48 ? `${hours}h` : `${Math.floor(hours / 24)}d`;
}

export function shortDay(value: string): string {
  return new Date(`${value}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}

export const JOB_STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  active: "Active",
  on_hold: "On hold",
  filled: "Filled",
  closed: "Closed",
};

export const CHANNEL_LABELS: Record<string, string> = { sms: "Text", email: "Email" };
