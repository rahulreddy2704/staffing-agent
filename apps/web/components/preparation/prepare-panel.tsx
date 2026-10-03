"use client";

import { CircleCheck, CircleHelp, CircleX, LoaderCircle, RotateCw } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { TailoredResume } from "@/components/preparation/tailored-resume";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import {
  READINESS_LABELS,
  RTR_METHOD_LABELS,
  canApply,
  checkKey,
  pairPath,
  type Check,
  type Preparation,
  type RtrMethod,
  type TailoredResume as Tailored,
} from "@/lib/preparation";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;
const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

const STATUS_ICONS = {
  passed: { Icon: CircleCheck, className: "text-emerald-700 dark:text-emerald-400", label: "Passed" },
  failed: { Icon: CircleX, className: "text-destructive", label: "Failed" },
  unknown: { Icon: CircleHelp, className: "text-amber-700 dark:text-amber-400", label: "Confirm" },
};

function CheckRow({ check, overridden }: { check: Check; overridden: boolean }) {
  const { Icon, className, label } = STATUS_ICONS[check.status];
  return (
    <li className="flex gap-2 py-1.5 text-sm">
      <Icon className={cn("mt-0.5 size-4 shrink-0", className)} aria-label={label} />
      <div className="min-w-0">
        <p className="font-medium">
          {check.label}
          {overridden ? <Badge variant="outline" className="ml-2 font-normal">Overridden</Badge> : null}
        </p>
        <p className="text-muted-foreground">{check.detail}</p>
      </div>
    </li>
  );
}

/**
 * Prepare & verify (BS4) for one consultant and requirement: the checklist, the consultant's
 * consent to be represented (RTR) and the tailored resume. A failed check blocks Apply unless
 * a recruiter overrides it with a reason (logged). `onContinue` gets the latest state once the
 * checks pass or are overridden.
 */
export function PreparePanel({ jobId, candidateId, onContinue }: { jobId: string; candidateId: string; onContinue: (prep: Preparation) => void }) {
  const path = pairPath(jobId, candidateId);
  const [prep, setPrep] = useState<Preparation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [method, setMethod] = useState<RtrMethod>("email");
  const [note, setNote] = useState("");

  const load = useCallback(async () => setPrep(await api<Preparation>(`${path}/preparation`)), [path]);

  useEffect(() => {
    // Opening the panel records a fresh verification and starts tailoring if there's none.
    let current = true;
    api<Preparation>(`${path}/preparation`, { method: "POST" })
      .then((next) => current && setPrep(next))
      .catch((err) => current && setError(message(err)));
    return () => {
      current = false;
    };
  }, [path]);

  const generating = prep?.tailored_resume?.status === "generating";
  useEffect(() => {
    if (!generating) return;
    const timer = window.setInterval(() => {
      load().catch(() => undefined); // try again on the next tick
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [generating, load]);

  async function act(task: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await task();
      await load();
      return true;
    } catch (err) {
      setError(message(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (prep === null) {
    return error ? (
      <p role="alert" className="px-4 text-sm text-destructive">
        {error}
      </p>
    ) : (
      <p role="status" className="flex items-center gap-2 px-4 text-sm">
        <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
        Checking the consultant against this requirement…
      </p>
    );
  }

  const { verification, rtr, readiness } = prep;
  const overridden = new Set(verification?.overridden_checks ?? []);
  const recheck = () => act(() => api(`${path}/verifications`, { method: "POST" }));

  async function override(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!verification) return;
    if (await act(() => api(`/verifications/${encodeURIComponent(verification.id)}/override`, { method: "POST", body: { reason: reason.trim() } }))) setReason("");
  }

  async function confirmRtr(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // Recording consent changes the RTR check, so the checklist runs again.
    if (await act(() => api(`${path}/rtr`, { method: "PUT", body: { method, note: note.trim() || null } }))) {
      setNote("");
      await recheck();
    }
  }

  const resumeNote = readiness.tailored_resume_id
    ? "The approved tailored resume goes out."
    : prep.base_resume
      ? "No tailored resume is approved, so the consultant's own resume goes out."
      : "There's no resume on file.";

  return (
    <div className="space-y-6 px-4">
      <section aria-labelledby="prepare-checks" className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="prepare-checks" className="text-sm font-semibold">
            Checks
          </h3>
          <Button size="sm" variant="ghost" onClick={recheck} disabled={busy}>
            <RotateCw aria-hidden="true" />
            Check again
          </Button>
        </div>
        {verification ? (
          <ul className="divide-y" aria-label="Verification checklist">
            {verification.checks.map((check) => (
              <CheckRow key={check.name} check={check} overridden={check.status === "failed" && overridden.has(checkKey(check))} />
            ))}
          </ul>
        ) : null}
        {verification?.overridden_by ? (
          <p className="text-sm text-muted-foreground">
            Overridden by {verification.overridden_by.name}
            {verification.overridden_at ? ` on ${formatDateTime(verification.overridden_at)}` : ""}: {verification.override_reason}
          </p>
        ) : null}
        {readiness.status === "failed" && verification ? (
          <form onSubmit={override} className="space-y-2 rounded-md border border-dashed p-3" aria-label="Override failed checks">
            <Label htmlFor="override-reason">Apply anyway? Say why (it&apos;s logged with your name)</Label>
            <textarea id="override-reason" value={reason} onChange={(event) => setReason(event.target.value)} rows={2} minLength={5} maxLength={500} required className={TEXTAREA} />
            <Button type="submit" size="sm" variant="outline" disabled={busy || reason.trim().length < 5}>
              Override failed checks
            </Button>
          </form>
        ) : null}
      </section>

      <section aria-labelledby="prepare-rtr" className="space-y-2">
        <h3 id="prepare-rtr" className="text-sm font-semibold">
          Consent and right to represent
        </h3>
        {rtr ? (
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <p>
              {RTR_METHOD_LABELS[rtr.method]}
              {rtr.confirmed_by ? `, recorded by ${rtr.confirmed_by.name}` : ""} on {formatDateTime(rtr.confirmed_at)}
              {rtr.note ? ` · ${rtr.note}` : ""}
            </p>
            <Button size="sm" variant="ghost" onClick={() => act(async () => {
              await api(`${path}/rtr`, { method: "DELETE" });
              await api(`${path}/verifications`, { method: "POST" });
            })} disabled={busy}>
              Withdraw
            </Button>
          </div>
        ) : (
          <form onSubmit={confirmRtr} className="flex flex-wrap items-end gap-2" aria-label="Record consent">
            <div className="space-y-1.5">
              <Label htmlFor="rtr-method">How the consultant agreed</Label>
              <NativeSelect id="rtr-method" value={method} onChange={(event) => setMethod(event.target.value as RtrMethod)}>
                {Object.entries(RTR_METHOD_LABELS).map(([value, label]) => (
                  <NativeSelectOption key={value} value={value}>
                    {label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <div className="min-w-40 flex-1 space-y-1.5">
              <Label htmlFor="rtr-note">Note (optional)</Label>
              <input id="rtr-note" value={note} onChange={(event) => setNote(event.target.value)} maxLength={500} className={TEXTAREA} />
            </div>
            <Button type="submit" size="sm" disabled={busy}>
              Record consent
            </Button>
          </form>
        )}
      </section>

      <section aria-labelledby="prepare-resume" className="space-y-2">
        <h3 id="prepare-resume" className="text-sm font-semibold">
          Tailored resume
        </h3>
        <TailoredResume
          tailored={prep.tailored_resume}
          hasResume={prep.base_resume !== null}
          onChanged={(next: Tailored) => {
            setPrep({ ...prep, tailored_resume: next });
            void load();
          }}
          onRetailor={async () => {
            await api(`${path}/tailored-resumes`, { method: "POST" });
            await load();
          }}
        />
      </section>

      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="space-y-2 border-t pt-4" role="group" aria-label="Ready to apply?">
        <p className="text-sm">
          <Badge variant={canApply(readiness) ? "secondary" : "destructive"}>{READINESS_LABELS[readiness.status]}</Badge> <span className="text-muted-foreground">{resumeNote}</span>
        </p>
        {!canApply(readiness) && readiness.blocking.length ? (
          <ul className="list-disc pl-5 text-sm text-muted-foreground">
            {readiness.blocking.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : null}
        <Button onClick={() => onContinue(prep)} disabled={busy || !canApply(readiness)}>
          Continue to apply
        </Button>
      </div>
    </div>
  );
}
