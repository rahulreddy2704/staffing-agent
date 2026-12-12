/** Requirement sources (BS1): types matching apps/api/app/modules/sources/schemas.py, plus labels. */

export type SourceAdapter = "email_inbox" | "dice" | "indeed" | "linkedin" | "public_site";
export type SourceProvider = "imap" | "apify" | "theirstack" | "scrapling";
export type RunStatus = "succeeded" | "failed";
export type RunTrigger = "schedule" | "manual";

export type ConfigValue = string | number | boolean | string[] | null;

export interface SourceRun {
  id: string;
  trigger: RunTrigger;
  status: RunStatus;
  started_at: string;
  finished_at: string;
  fetched_count: number;
  created_count: number;
  duplicate_count: number;
  skipped_count: number;
  error: string | null;
  details: Record<string, unknown>;
}

export interface Source {
  id: string;
  name: string;
  adapter: SourceAdapter;
  provider: SourceProvider;
  config: Record<string, ConfigValue>;
  has_secret: boolean;
  schedule_minutes: number;
  enabled: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_success_at: string | null;
  last_status: RunStatus | null;
  last_error: string | null;
  consecutive_failures: number;
  created_at: string;
  posting_count: number;
  last_run: SourceRun | null;
}

export interface CatalogField {
  name: string;
  label: string;
  kind: "text" | "number" | "boolean" | "list";
  required: boolean;
  default: ConfigValue;
  help: string | null;
  minimum: number | null;
  maximum: number | null;
}

export interface CatalogAdapter {
  adapter: SourceAdapter;
  provider: SourceProvider;
  label: string;
  secret_label: string;
  fields: CatalogField[];
}

export interface RawPosting {
  id: string;
  source_id: string;
  title: string | null;
  company: string | null;
  location_text: string | null;
  url: string | null;
  posted_at: string | null;
  fetched_at: string;
  last_seen_at: string;
  sender_email: string | null;
  sender_name: string | null;
}

/** How the feeds are doing right now: the strip above the source list. */
export interface GateSource {
  source_id: string;
  source_name: string;
  days: number;
  evaluated: number;
  passed: number;
  rejected: Record<string, number>;
}

export interface PullSummary {
  running: number;
  failing: number;
  paused: number;
  last_pull_at: string | null;
  next_pull_at: string | null;
  new_this_hour: number;
  gate_mode: "observe" | "enforce";
  gate: GateSource[];
  bench_empty: boolean;
}

export interface RawPostingDetail extends RawPosting {
  external_id: string;
  source_message_id: string | null;
  body: string;
  raw: Record<string, unknown>;
}

export interface SourceInput {
  name?: string;
  adapter?: SourceAdapter;
  provider?: SourceProvider;
  config?: Record<string, ConfigValue>;
  secret?: string;
  schedule_minutes?: number;
  enabled?: boolean;
}

export const SCHEDULE_OPTIONS: ReadonlyArray<{ minutes: number; label: string }> = [
  { minutes: 30, label: "Every 30 minutes" },
  { minutes: 60, label: "Every hour" },
  { minutes: 120, label: "Every 2 hours" },
  { minutes: 240, label: "Every 4 hours" },
  { minutes: 480, label: "Every 8 hours" },
  { minutes: 1440, label: "Once a day" },
];

export function scheduleLabel(minutes: number): string {
  const known = SCHEDULE_OPTIONS.find((option) => option.minutes === minutes);
  if (known) return known.label;
  return minutes % 60 === 0 ? `Every ${minutes / 60} hours` : `Every ${minutes} minutes`;
}

export function catalogEntry(catalog: CatalogAdapter[], source: Pick<Source, "adapter" | "provider">): CatalogAdapter | undefined {
  return catalog.find((item) => item.adapter === source.adapter && item.provider === source.provider);
}

/** "12 new, 3 repeats" for a run; skipped messages only when there were some. */
export function runSummary(run: SourceRun): string {
  if (run.status === "failed") return "Failed";
  const parts = [`${run.created_count} new`, `${run.duplicate_count} ${run.duplicate_count === 1 ? "repeat" : "repeats"}`];
  if (run.skipped_count) parts.push(`${run.skipped_count} skipped`);
  return parts.join(", ");
}

/** Default form values for an adapter's settings. */
export function defaultConfig(entry: CatalogAdapter): Record<string, ConfigValue> {
  return Object.fromEntries(entry.fields.map((field) => [field.name, field.default ?? (field.kind === "list" ? [] : null)]));
}

/** Form text back into the settings the API expects; empty optional fields fall back to defaults. */
export function configFromForm(entry: CatalogAdapter, data: FormData): Record<string, ConfigValue> {
  const config: Record<string, ConfigValue> = {};
  for (const field of entry.fields) {
    const key = `config.${field.name}`;
    if (field.kind === "boolean") {
      config[field.name] = data.get(key) === "on";
      continue;
    }
    const raw = String(data.get(key) ?? "").trim();
    if (field.kind === "list") {
      config[field.name] = raw
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
    } else if (raw === "") {
      if (field.required) config[field.name] = "";
    } else {
      config[field.name] = field.kind === "number" ? Number(raw) : raw;
    }
  }
  return config;
}
