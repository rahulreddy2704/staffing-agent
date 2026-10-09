import type { Role } from "@/lib/types";

const ROLE_LABELS: Record<Role, string> = {
  owner: "Owner",
  admin: "Admin",
  recruiter: "Recruiter",
  bench_sales: "Bench sales",
};

export function roleLabel(role: string): string {
  if (role in ROLE_LABELS) return ROLE_LABELS[role as Role];
  return role.charAt(0).toUpperCase() + role.slice(1);
}

/** "a recruiter" / "an admin" for sentences. */
export function roleWithArticle(role: string): string {
  const label = roleLabel(role).toLowerCase();
  return /^[aeiou]/.test(label) ? `an ${label}` : `a ${label}`;
}

export function firstName(name: string): string {
  return name.trim().split(/\s+/)[0] ?? "";
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const letters = parts.length === 1 ? parts[0].slice(0, 1) : `${parts[0][0]}${parts[parts.length - 1][0]}`;
  return letters.toUpperCase();
}

const relativeFormatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const dateTimeFormatter = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short" });
const utcDateTimeFormatter = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });

const MINUTE = 60;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** "just now", "5 minutes ago", "yesterday", "in 7 days", "3 weeks ago", ... */
export function formatRelativeTime(value: string, now: number = Date.now()): string {
  const time = new Date(value).getTime();
  if (Number.isNaN(time)) return "unknown";

  const seconds = (time - now) / 1000;
  const abs = Math.abs(seconds);

  if (abs < 45) return "just now";
  if (abs < 45 * MINUTE) return relativeFormatter.format(Math.round(seconds / MINUTE), "minute");
  if (abs < 22 * HOUR) return relativeFormatter.format(Math.round(seconds / HOUR), "hour");
  // Days up to two weeks, so a 7-day invite reads "in 7 days" rather than "next week".
  if (abs < 14 * DAY) return relativeFormatter.format(Math.round(seconds / DAY), "day");
  if (abs < 60 * DAY) return relativeFormatter.format(Math.round(seconds / (7 * DAY)), "week");
  if (abs < 365 * DAY) return relativeFormatter.format(Math.round(seconds / (30 * DAY)), "month");
  return relativeFormatter.format(Math.round(seconds / (365 * DAY)), "year");
}

/** In the runtime's timezone, or in UTC when `utc` is set (the same text on server and client). */
export function formatDateTime(value: string, utc = false): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : (utc ? utcDateTimeFormatter : dateTimeFormatter).format(date);
}
