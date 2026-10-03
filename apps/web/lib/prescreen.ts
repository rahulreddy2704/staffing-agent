/** Pre-screens (C5): the candidate's public chat and the recruiter's results. */

export type PrescreenStatus = "active" | "completed" | "knocked_out" | "declined" | "expired" | "cancelled";
export type TurnRole = "assistant" | "candidate";

export interface PublicTurn {
  role: TurnRole;
  body: string;
}

/** What the candidate sees at /s/[token]: no score, flags or summary. */
export interface PublicScreen {
  agency_name: string;
  job_title: string;
  status: PrescreenStatus;
  turns: PublicTurn[];
  options: string[];
  answered: number;
  total: number;
  expires_at: string;
}

export interface Prescreen {
  id: string;
  job_id: string;
  candidate: { id: string; full_name: string };
  status: PrescreenStatus;
  fit_score: number | null;
  summary: string[];
  red_flags: string[];
  knockouts: string[];
  block_reason: string | null;
  answered: number;
  total: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  expires_at: string;
}

export interface PrescreenAnswer {
  key: string;
  kind: string;
  question: string;
  skill: string | null;
  answer: string | null;
  rating: number | null;
  follow_ups: number;
}

export interface PrescreenDetail extends Prescreen {
  job_title: string | null;
  answers: PrescreenAnswer[];
  turns: (PublicTurn & { created_at: string })[];
  prompt_id: string | null;
}

export interface PrescreenSettings {
  auto_send: boolean;
  questions: string[];
  rate_tolerance_pct: number;
  knockout_no_work_auth: boolean;
  knockout_sponsorship: boolean;
  link_days: number;
}

export const PRESCREEN_STATUS_LABELS: Record<PrescreenStatus, string> = {
  active: "Pre-screen sent",
  completed: "Pre-screened",
  knocked_out: "Knocked out",
  declined: "Declined",
  expired: "Pre-screen expired",
  cancelled: "Pre-screen not sent",
};

export const KNOCKOUT_LABELS: Record<string, string> = {
  rate_above_max: "Rate well above the max",
  no_work_authorization: "No US work authorization",
  needs_sponsorship: "Needs sponsorship",
};

/** The latest screen per candidate (the API lists newest first). */
export function latestByCandidate(screens: Prescreen[]): Map<string, Prescreen> {
  const latest = new Map<string, Prescreen>();
  for (const screen of screens) if (!latest.has(screen.candidate.id)) latest.set(screen.candidate.id, screen);
  return latest;
}
