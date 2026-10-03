import type { Submission, SubmissionStatus } from "@/lib/submissions";
import type { BenchStatus } from "@/lib/types";

// --- API types (apps/api/app/modules/submissions/schemas.py, bench/schemas.py) -----------------

export interface BoardItem extends Submission {
  vendor_responded_at: string | null;
  interviewed_at: string | null;
  placed_at: string | null;
  followed_up_at: string | null;
  vendor: { id: string; company: string } | null;
  /** Still "applied" with no news for 48 hours. */
  follow_up_due: boolean;
}

export interface Board {
  items: BoardItem[];
  total: number;
  counts: Record<SubmissionStatus, number>;
  follow_ups_due: number;
}

export interface Dashboard {
  days: number;
  since: string;
  generated_at: string;
  on_bench: number;
  by_status: Record<BenchStatus, number>;
  average_days: number | null;
  median_days: number | null;
  longest_days: number | null;
  aging: Record<string, number>;
  by_owner: { owner_id: string | null; owner: string; consultants: number; average_days: number | null }[];
  submissions: number;
  submissions_per_day: number;
  submissions_per_consultant_per_day: number | null;
  by_recruiter: { id: string; name: string; submissions: number; per_day: number }[];
  consultants: DashboardConsultant[];
  requirements: number;
  c2c_requirements: number;
  c2c_share: number | null;
  by_source: { source: string; requirements: number; c2c: number; per_day: number }[];
  by_day: { day: string; requirements: number; c2c: number; submissions: number }[];
  interviews: number;
  placements: number;
  interview_rate: number | null;
  placement_rate: number | null;
  quiet: DashboardConsultant[];
  vendors: { vendor_id: string; company: string; sent: number; responded: number; interviews: number; placements: number; response_rate: string | null }[];
  follow_ups_due: number;
}

export interface DashboardConsultant {
  id: string;
  name: string;
  bench_status: BenchStatus;
  owner: string | null;
  days_on_bench: number | null;
  submissions: number;
  interviews: number;
  last_submitted_at: string | null;
}

// --- The board ---------------------------------------------------------------------------------

/** The board's columns, in the order a submission moves through them. */
export const BOARD_COLUMNS: { status: SubmissionStatus; label: string }[] = [
  { status: "ready", label: "Ready" },
  { status: "applied", label: "Applied" },
  { status: "vendor_ack", label: "Vendor replied" },
  { status: "interview", label: "Interview" },
  { status: "placed", label: "Placed" },
  { status: "rejected", label: "Rejected" },
];

/** Where a sent submission can be moved to (BS5's set_status; withdrawing has its own action). */
export const MOVE_TO: SubmissionStatus[] = ["applied", "vendor_ack", "interview", "placed", "rejected"];

export const PERIODS = [7, 14, 30] as const;
export type Period = (typeof PERIODS)[number];

export function parsePeriod(value: string | string[] | undefined): Period {
  const days = Number(Array.isArray(value) ? value[0] : value);
  return (PERIODS as readonly number[]).includes(days) ? (days as Period) : 7;
}

export interface BoardFilters {
  recruiter: string;
  q: string;
  followUp: boolean;
}

type SearchParams = Record<string, string | string[] | undefined>;

function first(value: string | string[] | undefined): string {
  return (Array.isArray(value) ? value[0] : value) ?? "";
}

export function parseBoardFilters(params: SearchParams): BoardFilters {
  return { recruiter: first(params.recruiter).slice(0, 40), q: first(params.q).slice(0, 200), followUp: first(params.follow_up) === "true" };
}

export function boardQuery(filters: BoardFilters): string {
  const query = new URLSearchParams({ limit: "200" });
  if (filters.recruiter) query.set("recruiter", filters.recruiter);
  if (filters.q) query.set("q", filters.q);
  if (filters.followUp) query.set("follow_up", "true");
  return query.toString();
}

export function percent(value: number | null | string): string {
  if (value === null) return "—";
  return `${Math.round(Number(value) * 100)}%`;
}
