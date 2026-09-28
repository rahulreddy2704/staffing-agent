"use client";

import { CircleAlert, LoaderCircle, RotateCw, Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { MatchCard } from "@/components/matching/match-card";
import { ContactSheet, RejectSheet } from "@/components/matching/match-sheets";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import {
  MATCH_VIEWS,
  exclusionSummary,
  runSummary,
  viewCount,
  type ContactChannel,
  type Match,
  type MatchList,
  type MatchRun,
  type MatchView,
  type RejectionReason,
} from "@/lib/matching";
import type { JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;
const FIRST_PAGE = 20;
const FETCH_LIMIT = 100;

function fetchMatches(jobId: string, view: MatchView): Promise<MatchList> {
  const statuses = MATCH_VIEWS.find((item) => item.id === view)?.statuses ?? [];
  const query = new URLSearchParams({ limit: String(FETCH_LIMIT) });
  for (const status of statuses) query.append("status", status);
  return api<MatchList>(`/jobs/${encodeURIComponent(jobId)}/matches?${query}`);
}

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function RunHeader({ run, stale, canRun, busy, onRun }: { run: MatchRun | null; stale: boolean; canRun: boolean; busy: boolean; onRun: () => void }) {
  const running = run?.status === "queued";
  const excluded = run && run.status === "completed" ? exclusionSummary(run) : null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1 text-sm">
          {running ? (
            <p role="status" className="flex items-center gap-2">
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              Matching candidates… This usually takes a few seconds.
            </p>
          ) : run?.status === "completed" ? (
            <>
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{runSummary(run)}</span>
                <Badge variant="secondary">
                  {run.ranker === "ai" ? <Sparkles aria-hidden="true" /> : null}
                  {run.ranker === "ai" ? "Ranked by AI" : "Ranked by rules"}
                </Badge>
              </p>
              {excluded ? <p className="text-muted-foreground">Left out: {excluded}.</p> : null}
            </>
          ) : run === null ? (
            <p className="text-muted-foreground">No matching run yet.</p>
          ) : null}
        </div>
        {canRun ? (
          <Button variant="outline" size="sm" onClick={onRun} disabled={busy || running}>
            <RotateCw aria-hidden="true" />
            Re-run matching
          </Button>
        ) : null}
      </div>
      {run?.status === "failed" ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{run.error ?? "Matching failed."}</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {run?.status === "completed" && run.warning ? (
        <Alert>
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{run.warning}</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {stale && !running ? (
        <p className="rounded-lg border border-dashed p-3 text-sm" role="note">
          The requirements changed after these results were made. Re-run matching to update them.
        </p>
      ) : null}
    </div>
  );
}

export function MatchesPanel({ jobId, jobStatus }: { jobId: string; jobStatus: JobStatus }) {
  const [view, setView] = useState<MatchView>("open");
  const [list, setList] = useState<MatchList | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<Match | null>(null);
  const [contacting, setContacting] = useState<Match | null>(null);
  const [sheetError, setSheetError] = useState<string | null>(null);

  const load = useCallback(async () => setList(await fetchMatches(jobId, view)), [jobId, view]);

  useEffect(() => {
    // Ignore a response for a view the user has already left.
    let current = true;
    fetchMatches(jobId, view)
      .then((next) => current && setList(next))
      .catch((err) => current && setError(message(err)));
    return () => {
      current = false;
    };
  }, [jobId, view]);

  const running = list?.run?.status === "queued";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      load().catch(() => undefined); // try again on the next tick
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, load]);

  async function act(run: () => Promise<unknown>, onError: (text: string) => void = setError): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await run();
      await load();
      return true;
    } catch (err) {
      onError(message(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const patch = (match: Match, body: Record<string, unknown>) => api<Match>(`/matches/${encodeURIComponent(match.id)}`, { method: "PATCH", body });
  const canRun = jobStatus === "active" || jobStatus === "on_hold";

  if (jobStatus === "draft") {
    return <p className="rounded-xl border border-dashed px-6 py-12 text-center text-sm text-muted-foreground">Activate the job to match candidates. Matching starts on its own.</p>;
  }

  const items = list?.items ?? [];
  const shown = showAll ? items : items.slice(0, FIRST_PAGE);
  return (
    <div className="space-y-4">
      {list ? (
        <RunHeader run={list.run} stale={list.stale} canRun={canRun} busy={busy} onRun={() => act(() => api(`/jobs/${encodeURIComponent(jobId)}/matches/run`, { method: "POST" }))} />
      ) : null}
      {error ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{error}</p>
          </AlertDescription>
        </Alert>
      ) : null}

      <div role="group" aria-label="Show matches" className="flex flex-wrap gap-1">
        {MATCH_VIEWS.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={view === item.id}
            onClick={() => {
              setView(item.id);
              setShowAll(false);
            }}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              view === item.id ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
            {list ? <span className="ml-1.5 text-xs text-muted-foreground tabular-nums">{viewCount(item, list.counts)}</span> : null}
          </button>
        ))}
      </div>

      {list === null ? (
        <div className="space-y-3" aria-hidden="true">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-28 w-full" />
        </div>
      ) : items.length === 0 ? (
        <p className="rounded-xl border border-dashed px-6 py-12 text-center text-sm text-muted-foreground">
          {running ? "Matching candidates…" : view === "open" ? "No candidates match this job yet. Add candidates or loosen the requirements, then re-run matching." : "None here yet."}
        </p>
      ) : (
        <>
          <ol className="space-y-3" aria-label="Matches">
            {shown.map((match) => (
              <MatchCard
                key={match.id}
                match={match}
                busy={busy}
                readOnly={!canRun}
                onShortlist={() => act(() => patch(match, { status: "shortlisted" }))}
                onReset={() => act(() => patch(match, { status: "new" }))}
                onReject={() => {
                  setSheetError(null);
                  setRejecting(match);
                }}
                onContact={() => {
                  setSheetError(null);
                  setContacting(match);
                }}
              />
            ))}
          </ol>
          {items.length > shown.length ? (
            <Button variant="outline" className="w-full" onClick={() => setShowAll(true)}>
              Show {items.length - shown.length} more
            </Button>
          ) : null}
        </>
      )}

      <RejectSheet
        match={rejecting}
        busy={busy}
        error={sheetError}
        onClose={() => setRejecting(null)}
        onReject={async (reason: RejectionReason, note: string) => {
          if (rejecting && (await act(() => patch(rejecting, { status: "rejected", rejection_reason: reason, rejection_note: note || null }), setSheetError))) setRejecting(null);
        }}
      />
      <ContactSheet
        match={contacting}
        busy={busy}
        error={sheetError}
        onClose={() => setContacting(null)}
        onContacted={async (channel: ContactChannel) => {
          if (contacting && (await act(() => api(`/matches/${encodeURIComponent(contacting.id)}/contacted`, { method: "POST", body: { channel } }), setSheetError))) setContacting(null);
        }}
      />
    </div>
  );
}
