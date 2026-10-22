export interface Slot { id: string; starts_at: string; ends_at: string }
export interface PublicSchedule {
  agency_name: string; candidate_first_name: string; job_title: string;
  status: "open" | "booked" | "expired" | "cancelled";
  interview_type: "phone" | "video" | "onsite"; duration_minutes: number;
  timezone: string; expires_at: string; slots: Slot[]; other_times_requested: boolean; cutoff_hours: number;
  booking: null | { starts_at: string; ends_at: string; interview_type: string; location: string | null; meeting_link: string | null; can_change: boolean; can_change_until: string | null };
}
export interface Offer {
  id: string; status: "open" | "booked" | "cancelled" | "expired";
  timezone: string; other_times_note: string | null;
  slots: (Slot & { available: boolean })[];
  link: { sent: boolean; block_text: string | null };
}
export interface NeedsScheduling {
  submission_id: string; candidate: { id: string; full_name: string }; job: { id: string; title: string | null };
  reason: "no_times" | "awaiting_candidate" | "other_times_requested" | "offer_expired" | "link_not_sent";
  offer: Offer | null;
}
export interface Interview {
  id: string; status: "scheduled" | "completed" | "cancelled" | "no_show_candidate" | "no_show_client";
  candidate: { id: string; full_name: string }; job: { id: string; title: string | null };
  starts_at: string; ends_at: string; timezone: string; interview_type: string;
  location: string | null; meeting_link: string | null; awaiting_outcome: boolean;
  calendar_synced: boolean; calendar_error: string | null;
  candidate_stats: { ghosting: boolean; no_shows: number };
}
export interface SchedulingSettings {
  default_timezone: string; reminder_24h: boolean; reminder_1h: boolean; remind_client: boolean;
  link_days: number; candidate_cutoff_hours: number; no_show_flag_count: number;
}
export interface CalendarStatus {
  configured: ("google" | "microsoft")[]; default_timezone: string;
  connection: null | { provider: "google" | "microsoft"; account_email: string | null; status: "connected" | "error"; last_error: string | null };
}
