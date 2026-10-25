/** My day (mockup D). Mirrors the API's MyDayOut. */

export interface NewMatchItem {
  candidate_id: string;
  candidate_name: string;
  job_title: string | null;
  score: number;
}

export interface WaitingReplyItem {
  thread_id: string;
  candidate_name: string;
  last_inbound_at: string | null;
}

export interface QuietVendorItem {
  submission_id: string;
  candidate_name: string;
  end_client: string | null;
  applied_at: string | null;
}

export interface MyDay {
  target: number;
  submitted_today: number;
  new_matches: { count: number; high_score: number; items: NewMatchItem[] };
  waiting_replies: { count: number; oldest_at: string | null; items: WaitingReplyItem[] };
  quiet_vendors: { count: number; items: QuietVendorItem[] };
}
