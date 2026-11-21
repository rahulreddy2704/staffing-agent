import { CircleAlert, CircleCheck, CirclePause } from "lucide-react";

import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { type PullSummary } from "@/lib/sources";

interface PullStripProps {
  summary: PullSummary;
}

const REASON_LABELS: Record<string, string> = {
  stale: "Stale",
  not_us: "Not US",
  w2_only: "W2 only",
  no_third_party: "No third party",
  duplicate: "Duplicate",
  empty_bench: "Empty bench",
  no_bench_fit: "No bench fit",
};

/** The feed health line above the source list: what's running, what's failing, and when the next pull is. */
export function PullStrip({ summary }: PullStripProps) {
  const allRunning = summary.failing === 0 && summary.running > 0;
  return (
    <>
      <section aria-label="Pull status" className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border bg-card px-4 py-3 text-sm">
        {summary.running === 0 && summary.failing === 0 ? (
          <span className="text-muted-foreground">No feeds are running yet.</span>
        ) : allRunning ? (
          <span className="inline-flex items-center gap-1.5 font-medium">
            <CircleCheck aria-hidden="true" className="size-4 text-emerald-600" />
            All sources running
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 font-medium">
            <CircleAlert aria-hidden="true" className="size-4 text-destructive" />
            {summary.failing} {summary.failing === 1 ? "source" : "sources"} failing
          </span>
        )}

        {summary.last_pull_at ? (
          <span className="text-muted-foreground">
            Last pull <RelativeTime value={summary.last_pull_at} />
          </span>
        ) : null}
        {summary.next_pull_at ? (
          <span className="text-muted-foreground">
            Next pull <RelativeTime value={summary.next_pull_at} />
          </span>
        ) : null}
        {summary.new_this_hour > 0 ? <Badge variant="secondary">+{summary.new_this_hour} new this hour</Badge> : null}
        {summary.paused > 0 ? (
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <CirclePause aria-hidden="true" className="size-4" />
            {summary.paused} paused
          </span>
        ) : null}
      </section>
      {summary.bench_empty && summary.gate_mode === "enforce" ? (
        <p role="status" className="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          The bench has no marketed consultants, so postings that need one are held. They are re-checked when a consultant joins the bench or changes skills.
        </p>
      ) : null}
      {summary.gate.length > 0 ? (
        <section aria-label="Intake gate" className="mt-2 space-y-2 rounded-lg border bg-card px-4 py-3 text-sm">
          <div className="flex items-center gap-2">
            <span className="font-medium">Intake gate</span>
            <Badge variant={summary.gate_mode === "enforce" ? "default" : "secondary"}>
              {summary.gate_mode === "enforce" ? "Enforcing" : "Observe only (blocks nothing)"}
            </Badge>
          </div>
          {summary.gate.map((source) => (
            <div key={source.source_id} className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className="font-medium">{source.source_name}</span>
              <span className="text-muted-foreground">
                {source.evaluated} seen, {source.passed} passed in the last {source.days} days
              </span>
              {Object.entries(source.rejected).map(([reason, count]) => (
                <Badge key={reason} variant="outline">
                  {REASON_LABELS[reason] ?? reason} {count}
                </Badge>
              ))}
            </div>
          ))}
        </section>
      ) : null}
    </>
  );
}
