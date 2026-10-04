"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { RelativeTime } from "@/components/relative-time";
import { StatusChip } from "@/components/submittals/status-chip";
import { SubmittalSheet } from "@/components/submittals/submittal-sheet";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDuration, type Submittal } from "@/lib/submittals";

/** The approval queue: one row per submittal; Review opens the preview, edit and approve sheet. */
export function SubmittalQueue({ items, initialOpen }: { items: Submittal[]; initialOpen: string | null }) {
  const router = useRouter();
  const [open, setOpen] = useState<string | null>(initialOpen);

  return (
    <>
      <ul className="space-y-3" aria-label="Submittals">
        {items.map((item) => {
          const must = item.writeup.skills.filter((row) => row.kind === "must");
          const shown = must.filter((row) => row.found).length;
          return (
            <li
              key={item.id}
              className="flex flex-col gap-3 rounded-xl border bg-card p-4 sm:flex-row sm:items-center"
              aria-label={`${item.candidate.full_name} for ${item.job.title ?? "a job"}`}
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{item.candidate.full_name}</span>
                  <StatusChip status={item.client_status} />
                  {item.writeup.screening?.score != null ? <Badge variant="outline">Pre-screen {item.writeup.screening.score}/100</Badge> : null}
                </div>
                <p className="text-sm text-muted-foreground">
                  {[item.job.title, item.client?.name ?? item.end_client, must.length ? `${shown} of ${must.length} must-haves` : null, item.writeup.rate?.text]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <p className="text-xs text-muted-foreground">
                  {item.created_by ? `${item.created_by.name}, ` : null}
                  <RelativeTime value={item.created_at} />
                  {item.sent_at && item.time_to_submit_seconds != null ? ` · sent ${formatDuration(item.time_to_submit_seconds)} after the job came in` : null}
                </p>
              </div>
              <Button
                size="sm"
                variant={item.client_status === "pending_approval" ? "default" : "outline"}
                onClick={() => setOpen(item.id)}
                aria-label={`Review ${item.candidate.full_name}`}
              >
                Review
              </Button>
            </li>
          );
        })}
      </ul>
      <SubmittalSheet key={open ?? "closed"} id={open} onClose={() => setOpen(null)} onChanged={() => router.refresh()} />
    </>
  );
}
