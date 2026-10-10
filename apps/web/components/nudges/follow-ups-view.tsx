"use client";

import { BellOff, Check, Clock, Ghost, LoaderCircle, MessageSquare, UserRound } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { usePolled } from "@/components/outreach/use-polled";
import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import { KIND_LABELS, TRIGGER_LABELS, reasonText, type Fired, type FollowUp, type FollowUps } from "@/lib/nudges";

const REFRESH_MS = 60_000;
const SNOOZES = [
  { hours: 24, label: "Tomorrow" },
  { hours: 72, label: "3 days" },
  { hours: 168, label: "A week" },
];

function Task({ task, busy, onAct }: { task: FollowUp; busy: boolean; onAct: (task: FollowUp, action: "done" | "dismiss" | "snooze", hours?: number) => void }) {
  const Icon = task.kind === "ghosting_risk" ? Ghost : MessageSquare;
  const snoozed = task.snoozed_until !== null; // the API sends it only while the snooze lasts
  return (
    <li className="space-y-2 py-3" aria-label={`${KIND_LABELS[task.kind]}: ${task.candidate.full_name}`}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline" className="font-normal">
          <Icon aria-hidden="true" />
          {KIND_LABELS[task.kind]}
        </Badge>
        <Link href={`/candidates/${task.candidate.id}`} className="font-medium underline-offset-4 hover:underline">
          {task.candidate.full_name}
        </Link>
        {task.job ? (
          <Link href={`/jobs/${task.job.id}`} className="text-sm text-muted-foreground underline-offset-4 hover:underline">
            {task.job.title ?? "Untitled job"}
          </Link>
        ) : null}
        <span className="text-xs text-muted-foreground">
          <RelativeTime value={task.due_at} />
        </span>
        {snoozed ? (
          <Badge variant="secondary" className="font-normal">
            <BellOff aria-hidden="true" />
            Snoozed
          </Badge>
        ) : null}
      </div>
      <p className="text-sm">{task.reason}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => onAct(task, "done")} disabled={busy} aria-label={`Mark done: ${task.candidate.full_name}`}>
          <Check aria-hidden="true" />
          {task.kind === "client_followup" ? "I followed up" : "Done"}
        </Button>
        <NativeSelect
          size="sm"
          aria-label={`Snooze ${task.candidate.full_name}`}
          value=""
          disabled={busy}
          onChange={(event) => {
            if (event.target.value) onAct(task, "snooze", Number(event.target.value));
          }}
        >
          <NativeSelectOption value="">Snooze…</NativeSelectOption>
          {SNOOZES.map((choice) => (
            <NativeSelectOption key={choice.hours} value={choice.hours}>
              {choice.label}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <Button size="sm" variant="ghost" onClick={() => onAct(task, "dismiss")} disabled={busy} aria-label={`Dismiss: ${task.candidate.full_name}`}>
          Dismiss
        </Button>
      </div>
    </li>
  );
}

/** What a fired step did, in a few words. */
function firedText(step: Fired): string {
  if (step.trigger === "client_followup") return "Reminder added";
  if (step.trigger === "ghosting_risk") return "Flagged";
  if (step.status === "skipped") return `Skipped: ${reasonText(step.reason)}`;
  if (step.status === "cancelled") return `Stopped: ${reasonText(step.reason)}`;
  if (step.message_status === "scheduled") return "Held for quiet hours";
  if (step.message_status === "failed" || step.message_status === "blocked") return "Not sent";
  return "Sent";
}

/** The recruiter's follow-up list: client reminders and ghosting flags to act on, and what the rules did today. */
export function FollowUpsView({ isAdmin }: { isAdmin: boolean }) {
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const { data, error, loading, reload } = usePolled<FollowUps>(`/follow-ups?scope=${scope}`, REFRESH_MS);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function act(task: FollowUp, action: "done" | "dismiss" | "snooze", hours?: number) {
    setBusy(true);
    setProblem(null);
    try {
      await api(`/follow-ups/${encodeURIComponent(task.id)}/${action}`, { method: "POST", body: action === "snooze" ? { hours } : action === "done" ? {} : undefined });
      await reload();
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
        Loading…
      </p>
    );
  }
  if (error || !data) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {error ?? "The follow-ups couldn't be loaded."}
      </p>
    );
  }

  return (
    <div className="space-y-6">
      {isAdmin ? (
        <div className="flex items-center gap-2 text-sm">
          <UserRound className="size-4 text-muted-foreground" aria-hidden="true" />
          <NativeSelect size="sm" aria-label="Whose follow-ups" value={scope} onChange={(event) => setScope(event.target.value as "mine" | "all")}>
            <NativeSelectOption value="mine">Mine</NativeSelectOption>
            <NativeSelectOption value="all">Everyone&apos;s</NativeSelectOption>
          </NativeSelect>
        </div>
      ) : null}
      {problem ? (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      ) : null}

      <section aria-labelledby="todo-title">
        <Card>
          <CardHeader>
            <CardTitle>
              <h2 id="todo-title">To do</h2>
            </CardTitle>
            <CardDescription>Clients with no news on a submittal, and candidates who stopped answering. Nothing here is sent to anyone.</CardDescription>
          </CardHeader>
          <CardContent>
            {data.tasks.length ? (
              <ul className="divide-y" aria-label="Follow-ups to do">
                {data.tasks.map((task) => (
                  <Task key={task.id} task={task} busy={busy} onAct={act} />
                ))}
              </ul>
            ) : (
              <EmptyState icon={Check} title="Nothing to follow up" description="When a submittal has no news after the time set in Settings → Follow-ups, or a candidate ignores several nudges, it shows up here." />
            )}
          </CardContent>
        </Card>
      </section>

      <section aria-labelledby="fired-title">
        <Card>
          <CardHeader>
            <CardTitle>
              <h2 id="fired-title">What the rules did in the last 24 hours</h2>
            </CardTitle>
            <CardDescription>Automatic nudges also appear in each conversation and in the candidate&apos;s timeline.</CardDescription>
          </CardHeader>
          <CardContent>
            {data.fired_today.length ? (
              <ul className="divide-y" aria-label="Fired today">
                {data.fired_today.map((step) => (
                  <li key={step.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
                    <Badge variant="outline" className="font-normal">
                      {TRIGGER_LABELS[step.trigger]}
                    </Badge>
                    <Link href={`/candidates/${step.candidate.id}`} className="font-medium underline-offset-4 hover:underline">
                      {step.candidate.full_name}
                    </Link>
                    {step.job ? <span className="text-muted-foreground">{step.job.title ?? "Untitled job"}</span> : null}
                    <span className="text-muted-foreground">{firedText(step)}</span>
                    <span className="ml-auto inline-flex items-center gap-1 text-xs text-muted-foreground">
                      <Clock className="size-3" aria-hidden="true" />
                      <RelativeTime value={step.fired_at} />
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="py-2 text-sm text-muted-foreground">Nothing has fired in the last 24 hours.</p>
            )}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
