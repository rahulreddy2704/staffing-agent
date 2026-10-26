"use client";

import { CircleAlert, CircleCheck, LoaderCircle, RotateCw, Send, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { MatchCard } from "@/components/matching/match-card";
import { ContactSheet, RejectSheet } from "@/components/matching/match-sheets";
import { ContactTopSheet } from "@/components/outreach/contact-top-sheet";
import { MessageSheet } from "@/components/outreach/message-sheet";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import {
  exclusionSummary,
  matchViews,
  runSummary,
  viewCount,
  type ContactChannel,
  type Match,
  type MatchList,
  type MatchRun,
  type MatchStatus,
  type MatchesMode,
  type RejectionReason,
} from "@/lib/matching";
import { queuedSummary } from "@/lib/outreach";
import { latestByCandidate, type Prescreen } from "@/lib/prescreen";
import type { JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;
const FIRST_PAGE = 20;
const FETCH_LIMIT = 100;

function fetchMatches(jobId: string, mode: MatchesMode, view: string): Promise<MatchList> {
  const views = matchViews(mode);
  const statuses: readonly MatchStatus[] = (views.find((item) => item.id === view) ?? views[0]).statuses;
  const query = new URLSearchParams({ limit: String(FETCH_LIMIT) });
  for (const status of statuses) query.append("status", status);
  return api<MatchList>(`/jobs/${encodeURIComponent(jobId)}/matches?${query}`);
}

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function RunHeader({
  run,
  stale,
  canRun,
  busy,
  mode,
  onRun,
}: {
  run: MatchRun | null;
  stale: boolean;
  canRun: boolean;
  busy: boolean;
  mode: MatchesMode;
  onRun: () => void;
}) {
  const running = run?.status === "queued";
  const excluded = run && run.status === "completed" ? exclusionSummary(run) : null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1 text-sm">
          {running ? (
            <p role="status" className="flex items-center gap-2">
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              {mode === "requirement" ? "Matching the bench…" : "Matching candidates…"} This usually takes a few seconds.
            </p>
          ) : run?.status === "completed" ? (
            <>
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{runSummary(run, mode)}</span>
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
            {run === null && mode === "requirement" ? "Match the bench" : "Re-run matching"}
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

/**
 * A job's ranked candidates, or (mode "requirement") a C2C requirement's bench consultants:
 * there Apply replaces Contact now (`onApply`), and applied consultants move to Applied.
 * Changing `refreshKey` reloads the list (after an application, say).
 */
export function MatchesPanel({
  jobId,
  jobStatus,
  mode = "job",
  onApply,
  onConfirm,
  applyLocked = false,
  refreshKey = 0,
}: {
  jobId: string;
  jobStatus: JobStatus;
  mode?: MatchesMode;
  onApply?: (match: Match) => void;
  onConfirm?: (match: Match) => void;
  applyLocked?: boolean;
  refreshKey?: number;
}) {
  const router = useRouter();
  const views = matchViews(mode);
  const [view, setView] = useState<string>("open");
  const [list, setList] = useState<MatchList | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<Match | null>(null);
  const [contacting, setContacting] = useState<Match | null>(null);
  const [messaging, setMessaging] = useState<Match | null>(null);
  const [contactingTop, setContactingTop] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [sheetError, setSheetError] = useState<string | null>(null);

  const [screens, setScreens] = useState<Map<string, Prescreen>>(new Map());
  const load = useCallback(async () => setList(await fetchMatches(jobId, mode, view)), [jobId, mode, view]);

  // Pre-screen results (C5), refreshed with the list; the matches show without them.
  useEffect(() => {
    if (mode !== "job") return;
    let current = true;
    api<Prescreen[]>(`/jobs/${encodeURIComponent(jobId)}/prescreens`)
      .then((found) => current && setScreens(latestByCandidate(found)))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [jobId, mode, list]);

  useEffect(() => {
    // Ignore a response for a view the user has already left.
    let current = true;
    fetchMatches(jobId, mode, view)
      .then((next) => current && setList(next))
      .catch((err) => current && setError(message(err)));
    return () => {
      current = false;
    };
  }, [jobId, mode, view, refreshKey]);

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
    setNotice(null);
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
        <RunHeader run={list.run} stale={list.stale} canRun={canRun} busy={busy} mode={mode} onRun={() => act(() => api(`/jobs/${encodeURIComponent(jobId)}/matches/run`, { method: "POST" }))} />
      ) : null}
      {error ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{error}</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {notice ? (
        <Alert role="status">
          <CircleCheck className="text-green-600" aria-hidden="true" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-foreground">{notice}</p>
            <Button size="sm" variant="ghost" onClick={() => setNotice(null)}>
              Dismiss
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="group" aria-label="Show matches" className="flex flex-wrap gap-1">
          {views.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-pressed={view === item.id}
              disabled={busy}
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
        {mode === "job" && canRun && list && list.counts.new + list.counts.shortlisted > 0 ? (
          <Button
            size="sm"
            onClick={() => {
              setNotice(null);
              setContactingTop(true);
            }}
            disabled={busy}
          >
            <Send aria-hidden="true" />
            Contact top matches
          </Button>
        ) : null}
      </div>

      {list === null ? (
        <div className="space-y-3" aria-hidden="true">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-28 w-full" />
        </div>
      ) : items.length === 0 ? (
        <p className="rounded-xl border border-dashed px-6 py-12 text-center text-sm text-muted-foreground">
          {running
            ? mode === "requirement"
              ? "Matching the bench…"
              : "Matching candidates…"
            : view !== "open"
              ? "None here yet."
              : mode === "requirement"
                ? list.run === null
                  ? "The bench is matched once the posting is read. Match the bench to rank your consultants now."
                  : "No one on the bench fits this requirement yet. Consultants blocked by visa, tax terms, rate or location aren't ranked."
                : "No candidates match this job yet. Add candidates or loosen the requirements, then re-run matching."}
        </p>
      ) : (
        <>
          <ol className="space-y-3" aria-label="Matches">
            {shown.map((match) => (
              <MatchCard
                key={match.id}
                match={match}
                prescreen={screens.get(match.candidate.id)}
                busy={busy}
                readOnly={!canRun}
                mode={mode}
                applyLocked={applyLocked}
                onConfirm={mode === "requirement" && onConfirm ? () => onConfirm(match) : undefined}
                onShortlist={() => act(() => patch(match, { status: "shortlisted" }))}
                onReset={() => act(() => patch(match, { status: "new" }))}
                onReject={() => {
                  setSheetError(null);
                  setRejecting(match);
                }}
                onContact={() => {
                  setSheetError(null);
                  if (mode === "requirement") onApply?.(match);
                  else setContacting(match);
                }}
                onSubmittal={
                  mode === "job"
                    ? () =>
                        act(async () => {
                          const made = await api<{ id: string }>(`/jobs/${encodeURIComponent(jobId)}/candidates/${encodeURIComponent(match.candidate.id)}/submittal`, {
                            method: "POST",
                            body: {},
                          });
                          router.push(`/submittals?open=${encodeURIComponent(made.id)}`);
                        })
                    : undefined
                }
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
        question={rejecting ? `Why isn't ${rejecting.candidate.full_name} a fit for this ${mode === "requirement" ? "requirement" : "job"}?` : null}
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
        onMessage={() => {
          setMessaging(contacting);
          setContacting(null);
        }}
      />
      {mode === "job" ? (
        <>
          <MessageSheet match={messaging} onClose={() => setMessaging(null)} onSent={() => load().catch(() => undefined)} />
          <ContactTopSheet
            jobId={jobId}
            open={contactingTop}
            onClose={() => setContactingTop(false)}
            onQueued={(plan) => {
              setContactingTop(false);
              setNotice(`${queuedSummary(plan.counts)} Replies come back to the Inbox.`);
              load().catch(() => undefined);
            }}
          />
        </>
      ) : null}
    </div>
  );
}
