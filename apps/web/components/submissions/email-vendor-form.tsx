"use client";

import { LoaderCircle, Send } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import type { ApplyResult, Submission } from "@/lib/submissions";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";
const POLL_MS = 1500;
const POLL_LIMIT = 40;

/**
 * The vendor email, editable, sent from the recruiter's own mailbox. Sending is queued; this
 * waits for the worker's answer and reports sent (the submission is then applied) or why not.
 */
export function EmailVendorForm({ result, onSent }: { result: ApplyResult; onSent: (submission: Submission) => void }) {
  const draft = result.email_draft;
  const submissionId = result.submission.id;
  const [to, setTo] = useState(draft?.to ?? "");
  const [cc, setCc] = useState("");
  const [subject, setSubject] = useState(draft?.subject ?? "");
  const [body, setBody] = useState(draft?.body ?? "");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(result.submission.email?.status === "failed" ? result.submission.email.error : null);
  const polls = useRef(0);
  const timer = useRef<number | null>(null);

  useEffect(() => () => (timer.current ? window.clearTimeout(timer.current) : undefined), []);

  function wait() {
    timer.current = window.setTimeout(async () => {
      polls.current += 1;
      try {
        const next = await api<Submission>(`/submissions/${encodeURIComponent(submissionId)}`);
        if (next.email?.status === "sent") {
          setSending(false);
          onSent(next);
          return;
        }
        if (next.email?.status === "failed") {
          setSending(false);
          setError(next.email.error ?? "The email couldn't be sent.");
          return;
        }
      } catch {
        // Try again on the next tick.
      }
      if (polls.current < POLL_LIMIT) wait();
      else {
        setSending(false);
        setError("Still sending. Check back in a minute: the submission updates when the email goes out.");
      }
    }, POLL_MS);
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSending(true);
    setError(null);
    polls.current = 0;
    try {
      const queued = await api<Submission>(`/submissions/${encodeURIComponent(submissionId)}/email`, {
        method: "POST",
        body: { to: to.trim(), cc: cc.trim() || null, subject: subject.trim(), body },
      });
      if (queued.status === "applied") {
        setSending(false);
        onSent(queued);
      } else wait();
    } catch (err) {
      setSending(false);
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    }
  }

  if (!draft?.from_email) {
    return (
      <div className="space-y-2 rounded-md border border-dashed p-3 text-sm">
        <p>Vendor emails go out from your own mailbox, so replies come back to you.</p>
        <Link href="/settings/mailbox" className="font-medium underline">
          Connect your mailbox
        </Link>
      </div>
    );
  }

  return (
    <form onSubmit={send} className="space-y-3" aria-label="Email the vendor">
      <p className="text-sm text-muted-foreground">
        From <span className="font-medium text-foreground">{draft.from_email}</span>, with the resume attached.
      </p>
      <div className="space-y-1.5">
        <Label htmlFor="vendor-to">To</Label>
        <Input id="vendor-to" type="email" value={to} onChange={(event) => setTo(event.target.value)} required maxLength={320} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="vendor-cc">Cc (optional)</Label>
        <Input id="vendor-cc" type="email" value={cc} onChange={(event) => setCc(event.target.value)} maxLength={320} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="vendor-subject">Subject</Label>
        <Input id="vendor-subject" value={subject} onChange={(event) => setSubject(event.target.value)} required maxLength={300} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="vendor-body">Message</Label>
        <textarea id="vendor-body" value={body} onChange={(event) => setBody(event.target.value)} rows={12} required maxLength={20000} className={TEXTAREA} />
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <Button type="submit" disabled={sending}>
        {sending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <Send aria-hidden="true" />}
        {sending ? "Sending…" : "Send email"}
      </Button>
    </form>
  );
}
