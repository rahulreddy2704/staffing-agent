"use client";

import { Download, FileText, LoaderCircle, Pencil, RotateCw, Send } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { PlacementPrompt } from "@/components/nudges/placement-prompt";
import { StatusChip } from "@/components/submittals/status-chip";
import { WriteupForm, WriteupView, type WriteupEdits } from "@/components/submittals/submittal-writeup";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { CLIENT_STATUS_LABELS, MOVE_TO, formatDuration, resumeUrl, type MovableStatus, type SubmittalDetail } from "@/lib/submittals";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";
const POLL_MS = 1500;
const POLL_LIMIT = 40;

function message(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong. Please try again.";
}

function EmailForm({ detail, busy, onSend }: { detail: SubmittalDetail; busy: boolean; onSend: (body: Record<string, unknown>) => void }) {
  const draft = detail.email_draft;
  const [to, setTo] = useState(draft?.to ?? "");
  const [cc, setCc] = useState("");
  const [subject, setSubject] = useState(draft?.subject ?? "");
  const [body, setBody] = useState(draft?.body ?? "");

  if (!draft?.from_email) {
    return (
      <div className="space-y-2 rounded-md border border-dashed p-3 text-sm">
        <p>Submittals are emailed from your own mailbox, so the client replies to you.</p>
        <Link href="/settings/mailbox" className="font-medium underline">
          Connect your mailbox
        </Link>
      </div>
    );
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSend({
      delivery: "email",
      to: to.trim(),
      cc: cc.trim() || null,
      subject: subject.trim(),
      body,
    });
  }

  return (
    <form onSubmit={submit} className="space-y-3" aria-label="Email the client">
      <p className="text-sm text-muted-foreground">
        From <span className="font-medium text-foreground">{draft.from_email}</span>, with the resume (PDF) attached.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="submittal-to">To</Label>
          <Input id="submittal-to" type="email" value={to} onChange={(event) => setTo(event.target.value)} required maxLength={320} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="submittal-cc">Cc (optional)</Label>
          <Input id="submittal-cc" type="email" value={cc} onChange={(event) => setCc(event.target.value)} maxLength={320} />
        </div>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="submittal-subject">Subject</Label>
        <Input id="submittal-subject" value={subject} onChange={(event) => setSubject(event.target.value)} required maxLength={300} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="submittal-body">Message</Label>
        <textarea
          id="submittal-body"
          value={body}
          onChange={(event) => setBody(event.target.value)}
          rows={14}
          required
          maxLength={20000}
          className={TEXTAREA}
        />
      </div>
      <Button type="submit" disabled={busy}>
        {busy ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <Send aria-hidden="true" />}
        Approve and email
      </Button>
    </form>
  );
}

/**
 * One submittal: preview the write-up and resume, edit, then approve (email the client from your
 * mailbox, or mark it sent and download it for a portal/VMS) or reject. Once sent, move its status.
 * Keyed by `id` where it's used, so each submittal starts with fresh state.
 */
export function SubmittalSheet({ id, onClose, onChanged }: { id: string | null; onClose: () => void; onChanged: () => void }) {
  const [detail, setDetail] = useState<SubmittalDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<"view" | "edit" | "email" | "reject">("view");
  const [reason, setReason] = useState("");
  const [placing, setPlacing] = useState(false);
  const polls = useRef(0);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    if (!id) return;
    let current = true;
    api<SubmittalDetail>(`/submittals/${encodeURIComponent(id)}`)
      .then((found) => current && setDetail(found))
      .catch((err) => current && setError(message(err)));
    return () => {
      current = false;
    };
  }, [id]);

  useEffect(() => () => (timer.current ? window.clearTimeout(timer.current) : undefined), []);

  function settle(next: SubmittalDetail) {
    setDetail(next);
    setMode("view");
    onChanged();
  }

  // An approval whose email failed stays open, with the edited email, so it can be sent again.
  function finishApproval(next: SubmittalDetail) {
    if (next.status === "pending_approval" && next.email?.status === "failed") {
      setDetail(next);
      setError(next.email.error ?? "The email couldn't be sent.");
      onChanged();
      return;
    }
    settle(next);
  }

  // An email approval is queued; wait for the worker to send it (the status then reads Sent).
  function wait(submittalId: string) {
    timer.current = window.setTimeout(async () => {
      polls.current += 1;
      try {
        const next = await api<SubmittalDetail>(`/submittals/${encodeURIComponent(submittalId)}`);
        if (next.email?.status !== "queued") {
          setBusy(false);
          finishApproval(next);
          return;
        }
      } catch {
        // Try again on the next tick.
      }
      if (polls.current < POLL_LIMIT) wait(submittalId);
      else {
        setBusy(false);
        setError("Still sending. Check back in a minute: the status changes to Sent when the email goes out.");
      }
    }, POLL_MS);
  }

  async function act(path: string, method: "POST" | "PATCH", body: Record<string, unknown>) {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const next = await api<SubmittalDetail>(`/submittals/${encodeURIComponent(detail.id)}${path}`, { method, body });
      if (next.email?.status === "queued") {
        polls.current = 0;
        setDetail(next);
        wait(next.id);
        return;
      }
      if (path === "/approve") finishApproval(next);
      else settle(next);
    } catch (err) {
      setError(message(err));
    }
    setBusy(false);
  }

  // Rebuild from the current resume, job and screen; the approver's edits are kept.
  async function rebuild() {
    if (!detail || !window.confirm("Rebuild this submittal from the current resume and screen? Your edits are kept; it needs approving again.")) return;
    setBusy(true);
    setError(null);
    try {
      const path = `/jobs/${encodeURIComponent(detail.job.id)}/candidates/${encodeURIComponent(detail.candidate.id)}/submittal`;
      settle(await api<SubmittalDetail>(path, { method: "POST", body: { remake: true } }));
    } catch (err) {
      setError(message(err));
    }
    setBusy(false);
  }

  const save = (edits: WriteupEdits) =>
    act("", "PATCH", {
      fit: edits.fit,
      rate: edits.rate || null,
      availability: edits.availability || null,
      work_auth: edits.work_auth || null,
    });
  const pending = detail?.status === "pending_approval";

  return (
    <Sheet open={id !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-3xl">
        <PlacementPrompt
          name={placing && detail ? detail.candidate.full_name : null}
          busy={busy}
          onSubmit={(placement) => {
            setPlacing(false);
            void act("/status", "POST", { status: "placed", ...(placement ? { placement } : {}) });
          }}
          onClose={() => setPlacing(false)}
        />
        <SheetHeader>
          <SheetTitle>{detail ? `Submittal: ${detail.candidate.full_name}` : "Submittal"}</SheetTitle>
          <SheetDescription>{detail ? [detail.job.title, detail.client?.name ?? detail.end_client].filter(Boolean).join(" · ") : "Loading…"}</SheetDescription>
        </SheetHeader>
        <div className="space-y-5 px-4 pb-6 text-sm">
          {error ? (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          ) : null}
          {!detail ? null : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <StatusChip status={detail.client_status} />
                <span className="text-xs text-muted-foreground">
                  Built in {(detail.generation_ms / 1000).toFixed(1)}s{detail.mode === "ai" ? " with AI" : ""}
                  {detail.sent_at && detail.time_to_submit_seconds != null
                    ? ` · sent ${formatDuration(detail.time_to_submit_seconds)} after the job came in`
                    : ""}
                </span>
              </div>
              {detail.warning ? (
                <Alert>
                  <AlertDescription>{detail.warning}</AlertDescription>
                </Alert>
              ) : null}
              {detail.blocked.length ? (
                <details className="rounded-md border p-2">
                  <summary className="cursor-pointer">{detail.blocked.length} AI line(s) left out: not on the resume</summary>
                  <ul className="mt-2 space-y-1">
                    {detail.blocked.map((line) => (
                      <li key={line.text}>
                        <span className="line-through">{line.text}</span> <span className="text-muted-foreground">{line.reason}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}

              {mode === "edit" ? (
                <WriteupForm writeup={detail.writeup} busy={busy} error={null} onSave={save} onCancel={() => setMode("view")} />
              ) : (
                <WriteupView writeup={detail.writeup} />
              )}

              <div className="flex flex-wrap gap-2">
                <Button asChild variant="outline" size="sm">
                  <a href={resumeUrl(detail.id, "pdf")} target="_blank" rel="noreferrer">
                    <FileText aria-hidden="true" />
                    Resume (PDF)
                  </a>
                </Button>
                <Button asChild variant="outline" size="sm">
                  <a href={resumeUrl(detail.id, "docx")} download>
                    <Download aria-hidden="true" />
                    Resume (Word)
                  </a>
                </Button>
                {pending && mode === "view" ? (
                  <Button variant="outline" size="sm" onClick={() => setMode("edit")}>
                    <Pencil aria-hidden="true" />
                    Edit
                  </Button>
                ) : null}
                {pending && mode === "view" ? (
                  <Button variant="ghost" size="sm" onClick={rebuild} disabled={busy}>
                    <RotateCw aria-hidden="true" />
                    Rebuild
                  </Button>
                ) : null}
              </div>
              <p className="text-xs text-muted-foreground">The resume is in your agency&apos;s template, without the candidate&apos;s phone, email or links.</p>

              {pending && !detail.can_approve ? <p role="note">Waiting for an owner, an admin or the job&apos;s recruiter to approve.</p> : null}
              {pending && detail.can_approve && mode !== "edit" ? (
                <section aria-label="Approve or reject" className="space-y-3 rounded-xl border p-3">
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" onClick={() => setMode("email")} disabled={busy}>
                      <Send aria-hidden="true" />
                      Email the client
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => act("/approve", "POST", { delivery: "download", version: detail.version })}
                      disabled={busy}
                    >
                      Approve for portal upload
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setMode("reject")} disabled={busy}>
                      Reject
                    </Button>
                  </div>
                  {mode === "email" ? (
                    <EmailForm detail={detail} busy={busy} onSend={(body) => act("/approve", "POST", { ...body, version: detail.version })} />
                  ) : null}
                  {mode === "reject" ? (
                    <form
                      className="space-y-2"
                      aria-label="Reject the submittal"
                      onSubmit={(event) => {
                        event.preventDefault();
                        act("/reject", "POST", { reason: reason.trim() });
                      }}
                    >
                      <Label htmlFor="submittal-reason">Why not?</Label>
                      <textarea
                        id="submittal-reason"
                        value={reason}
                        onChange={(event) => setReason(event.target.value)}
                        rows={2}
                        maxLength={500}
                        required
                        className={TEXTAREA}
                      />
                      <Button type="submit" size="sm" variant="destructive" disabled={busy || !reason.trim()}>
                        Reject submittal
                      </Button>
                    </form>
                  ) : null}
                </section>
              ) : null}

              {detail.sent_at ? (
                <div className="space-y-1.5">
                  <Label htmlFor="submittal-status">Client status</Label>
                  <NativeSelect
                    id="submittal-status"
                    value={MOVE_TO.includes(detail.client_status as MovableStatus) ? detail.client_status : ""}
                    disabled={busy || detail.status === "withdrawn"}
                    onChange={(event) => (event.target.value === "placed" ? setPlacing(true) : act("/status", "POST", { status: event.target.value }))}
                  >
                    {MOVE_TO.map((status) => (
                      <NativeSelectOption key={status} value={status}>
                        {CLIENT_STATUS_LABELS[status]}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </div>
              ) : null}
              {detail.decision_note ? <p>Rejected: {detail.decision_note}</p> : null}
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
