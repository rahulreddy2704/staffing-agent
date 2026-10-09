import type { Agency, User } from "@/lib/types";

/** Jobs, Inbox, Submittals and the outreach and pre-screen settings. The API enforces the same rule. */
export function canUseRecruiting(user: User, agency: Agency): boolean {
  return agency.recruitment_enabled && user.role !== "bench_sales";
}

/** With Recruitment off, everyone in the database is a bench consultant. */
export function personNoun(agency: Agency): "candidate" | "consultant" {
  return agency.recruitment_enabled ? "candidate" : "consultant";
}
