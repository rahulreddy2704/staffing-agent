"use client";

import { CircleAlert, LoaderCircle, RotateCw, Sparkles } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { HotlistItemCard } from "@/components/hotlists/hotlist-item-card";
import { RejectSheet } from "@/components/matching/match-sheets";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { formatRelativeTime } from "@/lib/format";
import {
  HOTLIST_VIEWS,
  TRIGGER_LABELS,
  hotlistExclusions,
  hotlistRunSummary,
  type Hotlist,
  type HotlistItem,
  type HotlistView as View,
} from "@/lib/hotlists";
import type { RejectionReason } from "@/lib/matching";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function fetchHotlist(candidateId: string, view: View): Promise<Hotlist> {
  const statuses = HOTLIST_VIEWS.find((item) => item.id === view)?.statuses ?? [];
  const query = new URLSearchParams({ limit: "100" });
  for (const status of statuses) query.append("status", status);
  return api<Hotlist>(`/candidates/${encodeURIComponent(candidateId)}/hotlist?${query}`);
}

/** One consultant's hotlist: the open jobs that fit them best, and what the recruiter decided. */
export function HotlistView({ initial }: { initial: Hotlist }) {
  const candidateId = initial.consultant.id;
  const [view, setView] = useState<View>("new");
  const [hotlist, setHotlist] = useState<Hotlist>(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<HotlistItem | null>(null);
  const [sheetError, setSheetError] = useState<string | null>(null);

  // Every fetch takes a number; only the newest one may write. A reload started before the user
  // switched views would otherwise overwrite the list they are looking at.
  const latest = useRef(0);
  // A decision's reload runs after its PATCH returns, so it must read the view as it is then,
  // not the view from when the click happened.
  const viewRef = useRef(view);
  useEffect(() => {
    viewRef.current = view;
  }, [view]);

  const load = useCallback(async () => {
    const request = ++latest.current;
    const next = await fetchHotlist(candidateId, viewRef.current);
    if (request === latest.current) setHotlist(next);
  }, [candidateId]);

  useEffect(() => {
    const request = ++latest.current;
    fetchHotlist(candidateId, view)
      .then((next) => request === latest.current && setHotlist(next))
      .catch((err) => request === latest.current && setError(message(err)));
  }, [candidateId, view]);

  const run = hotlist.run;
  const running = run?.status === "queued";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      load().catch(() => undefined); // try again on the next tick
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, load]);

  async function act(task: () => Promise<unknown>, onError: (text: string) => void = setError): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await task();
      await load();
      return true;
    } catch (err) {
      onError(message(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const decide = (item: HotlistItem, body: Record<string, unknown>) => api(`/hotlist-items/${encodeURIComponent(item.id)}`, { method: "PATCH", body });
  const excluded = run?.status === "completed" ? hotlistExclusions(run) : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1 text-sm">
          {running ? (
            <p role="status" className="flex items-center gap-2">
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              Ranking open jobs… This usually takes a few seconds.
            </p>
          ) : run?.status === "completed" ? (
            <>
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{hotlistRunSummary(run)}</span>
                <Badge variant="secondary">
                  {run.ranker === "ai" ? <Sparkles aria-hidden="true" /> : null}
                  {run.ranker === "ai" ? "Ranked by AI" : "Ranked by rules"}
                </Badge>
              </p>
              <p className="text-muted-foreground">
                Made by {TRIGGER_LABELS[run.trigger]} {run.completed_at ? formatRelativeTime(run.completed_at) : null}.
                {excluded ? ` Left out: ${excluded}.` : null}
              </p>
            </>
          ) : run === null ? (
            <p className="text-muted-foreground">No hotlist yet. The morning run makes one, or refresh now.</p>
          ) : null}
        </div>
        <Button variant="outline" size="sm" onClick={() => act(() => api(`/candidates/${encodeURIComponent(candidateId)}/hotlist/refresh`, { method: "POST" }))} disabled={busy || running}>
          <RotateCw aria-hidden="true" />
          Refresh
        </Button>
      </div>
      {run?.status === "failed" ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{run.error ?? "The hotlist couldn't be made."}</p>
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
      {hotlist.stale && !running ? (
        <p className="rounded-lg border border-dashed p-3 text-sm" role="note">
          This consultant&apos;s profile or bench terms changed after the list was made. Refresh to update it.
        </p>
      ) : null}
      {error ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{error}</p>
          </AlertDescription>
        </Alert>
      ) : null}

      <div role="group" aria-label="Show jobs" className="flex flex-wrap gap-1">
        {HOTLIST_VIEWS.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={view === item.id}
            disabled={busy}
            onClick={() => setView(item.id)}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              view === item.id ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
            <span className="ml-1.5 text-xs text-muted-foreground tabular-nums">{hotlist.counts[item.statuses[0]] ?? 0}</span>
          </button>
        ))}
      </div>

      {hotlist.items.length === 0 ? (
        <p className="rounded-xl border border-dashed px-6 py-12 text-center text-sm text-muted-foreground">
          {running
            ? "Ranking open jobs…"
            : view === "new"
              ? "No open job fits this consultant right now. Jobs their visa, tax terms, rate or location rule out never show here."
              : "None here yet."}
        </p>
      ) : (
        <ol className="space-y-3" aria-label="Hotlist">
          {hotlist.items.map((item) => (
            <HotlistItemCard
              key={item.id}
              item={item}
              consultantId={candidateId}
              busy={busy}
              onShortlist={() => act(() => decide(item, { status: "shortlisted" }))}
              onReset={() => act(() => decide(item, { status: "new" }))}
              onReject={() => {
                setSheetError(null);
                setRejecting(item);
              }}
            />
          ))}
        </ol>
      )}

      <RejectSheet
        question={rejecting ? `Why isn't ${rejecting.job.title ?? "this job"} a fit for ${initial.consultant.full_name}?` : null}
        label="Reject job"
        busy={busy}
        error={sheetError}
        onClose={() => setRejecting(null)}
        onReject={async (reason: RejectionReason, note: string) => {
          if (rejecting && (await act(() => decide(rejecting, { status: "rejected", rejection_reason: reason, rejection_note: note || null }), setSheetError))) setRejecting(null);
        }}
      />
    </div>
  );
}
