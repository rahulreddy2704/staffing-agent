"use client";

import { CircleAlert, MessagesSquare } from "lucide-react";
import { useEffect, useState } from "react";

import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { KNOCKOUT_LABELS, PRESCREEN_STATUS_LABELS, type Prescreen, type PrescreenDetail } from "@/lib/prescreen";
import { cn } from "@/lib/utils";

const DONE = new Set(["completed", "knocked_out", "declined"]);

function Transcript({ id }: { id: string }) {
  const [detail, setDetail] = useState<PrescreenDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api<PrescreenDetail>(`/prescreens/${encodeURIComponent(id)}`, { signal: controller.signal })
      .then(setDetail)
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(err instanceof ApiError ? err.message : "Couldn't load the transcript.");
      });
    return () => controller.abort();
  }, [id]);

  if (error) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {error}
      </p>
    );
  }
  if (!detail) return <Skeleton className="h-40 w-full" />;
  return (
    <ol className="space-y-2" aria-label="Transcript">
      {detail.turns.map((turn, index) => (
        <li key={index} className={cn("flex", turn.role === "candidate" ? "justify-end" : "justify-start")}>
          <p className={cn("max-w-[85%] rounded-xl px-3 py-1.5 text-sm whitespace-pre-wrap [overflow-wrap:anywhere]", turn.role === "candidate" ? "bg-primary text-primary-foreground" : "bg-muted")}>
            <span className="sr-only">{turn.role === "candidate" ? `${detail.candidate.full_name}: ` : "Assistant: "}</span>
            {turn.body}
          </p>
        </li>
      ))}
    </ol>
  );
}

/** A candidate's pre-screen on their match card: score, the 5-line summary, red flags, transcript. */
export function PrescreenResult({ screen }: { screen: Prescreen }) {
  const [open, setOpen] = useState(false);
  const done = DONE.has(screen.status);
  return (
    <section className="space-y-2 rounded-lg border bg-muted/40 p-3" aria-label="Pre-screen">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-medium">Pre-screen</h3>
        <Badge variant={screen.status === "knocked_out" ? "destructive" : "secondary"}>{PRESCREEN_STATUS_LABELS[screen.status]}</Badge>
        {screen.fit_score !== null ? (
          <span className="text-sm font-semibold tabular-nums" aria-label={`Fit score ${screen.fit_score} out of 100`}>
            {screen.fit_score}/100
          </span>
        ) : null}
        {screen.knockouts.map((reason) => (
          <Badge key={reason} variant="outline" className="border-destructive/40 font-normal text-destructive">
            {KNOCKOUT_LABELS[reason] ?? reason}
          </Badge>
        ))}
        <span className="text-xs text-muted-foreground">
          {done && screen.completed_at ? (
            <>
              Finished <RelativeTime value={screen.completed_at} />
            </>
          ) : screen.status === "active" ? (
            `${screen.answered} of ${screen.total || "?"} answered`
          ) : null}
        </span>
      </div>
      {done ? (
        <>
          <ol className="space-y-0.5 text-sm" aria-label="Summary">
            {screen.summary.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ol>
          {screen.red_flags.length ? (
            <ul className="space-y-0.5 text-sm text-amber-800 dark:text-amber-300" aria-label="Red flags">
              {screen.red_flags.map((flag) => (
                <li key={flag} className="flex gap-1.5">
                  <CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                  {flag}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : null}
      {screen.total > 0 && screen.status !== "cancelled" ? (
        <Button size="xs" variant="ghost" onClick={() => setOpen(true)}>
          <MessagesSquare aria-hidden="true" />
          View transcript
        </Button>
      ) : null}
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
          <SheetHeader>
            <SheetTitle>Pre-screen: {screen.candidate.full_name}</SheetTitle>
            <SheetDescription>The full chat, as the candidate saw it.</SheetDescription>
          </SheetHeader>
          <div className="px-4 pb-6">{open ? <Transcript id={screen.id} /> : null}</div>
        </SheetContent>
      </Sheet>
    </section>
  );
}
