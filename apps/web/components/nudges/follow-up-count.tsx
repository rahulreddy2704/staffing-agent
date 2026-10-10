"use client";

import { usePolled } from "@/components/outreach/use-polled";

/** The sidebar's count of open follow-ups (recruiter reminders and ghosting flags). Hidden at zero. */
export function FollowUpCount() {
  const { data } = usePolled<{ count: number }>("/follow-ups/count", 60_000);
  if (!data || data.count === 0) return null;
  return (
    <span aria-label={`${data.count} open follow-ups`} className="ml-auto min-w-5 rounded-full bg-primary px-1.5 text-center text-xs font-medium text-primary-foreground tabular-nums">
      {data.count}
    </span>
  );
}
