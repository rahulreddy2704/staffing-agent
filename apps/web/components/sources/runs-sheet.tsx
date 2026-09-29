"use client";

import { useEffect, useState } from "react";

import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { runSummary, type Source, type SourceRun } from "@/lib/sources";

/** Notes an adapter left on a run: emails split, skipped messages, the searches run. */
function runNotes(run: SourceRun): string[] {
  const notes: string[] = [];
  const details = run.details;
  if (typeof details.messages === "number") notes.push(`${details.messages} emails read`);
  if (typeof details.split_emails === "number" && details.split_emails > 0) {
    notes.push(`${details.split_emails} split into several requirements`);
  }
  if (typeof details.left_for_next_run === "number" && details.left_for_next_run > 0) {
    notes.push(`${details.left_for_next_run} left for the next run`);
  }
  if (Array.isArray(details.searches)) {
    for (const search of details.searches as Array<{ keywords?: string; results?: number }>) {
      notes.push(`"${search.keywords}": ${search.results ?? 0} results`);
    }
  }
  return notes;
}

export function RunsSheet({ source, onClose }: { source: Source | null; onClose: () => void }) {
  const [runs, setRuns] = useState<SourceRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!source) return;
    let current = true;
    api<{ items: SourceRun[] }>(`/sources/${encodeURIComponent(source.id)}/runs`)
      .then((data) => current && setRuns(data.items))
      .catch((err) => current && setError(err instanceof ApiError ? err.message : "Couldn't load the runs."));
    return () => {
      current = false;
    };
  }, [source]);

  return (
    <Sheet
      open={source !== null}
      onOpenChange={(open) => {
        if (!open) {
          setRuns(null);
          setError(null);
          onClose();
        }
      }}
    >
      <SheetContent className="overflow-y-auto">
        <SheetHeader>
          <SheetTitle>Runs: {source?.name}</SheetTitle>
          <SheetDescription>The last 20 runs, newest first.</SheetDescription>
        </SheetHeader>
        <div className="px-4 pb-4">
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : runs === null ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : runs.length === 0 ? (
            <p className="text-sm text-muted-foreground">This source hasn&apos;t run yet.</p>
          ) : (
            <ol className="space-y-3">
              {runs.map((run) => (
                <li key={run.id} className="space-y-1 rounded-lg border p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={run.status === "succeeded" ? "secondary" : "destructive"}>
                      {run.status === "succeeded" ? "Succeeded" : "Failed"}
                    </Badge>
                    <RelativeTime value={run.started_at} className="text-muted-foreground" />
                    <span className="text-muted-foreground">· {run.trigger === "manual" ? "Run now" : "Scheduled"}</span>
                  </div>
                  {run.status === "succeeded" ? <p>{runSummary(run)}</p> : <p className="text-destructive">{run.error}</p>}
                  {runNotes(run).length ? <p className="text-muted-foreground">{runNotes(run).join(" · ")}</p> : null}
                </li>
              ))}
            </ol>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
