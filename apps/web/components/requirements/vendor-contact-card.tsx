"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { VENDOR_STEPS, stepIndex, type VendorContact } from "@/lib/vendor-contact";

interface VendorContactCardProps {
  jobId: string;
  /** Tells the page whether Apply may be offered. Called after each load and each step. */
  onUnlockedChange: (unlocked: boolean) => void;
}

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

const TEXTAREA = "w-full rounded-md border bg-background px-3 py-2 text-sm";

/**
 * The vendor step before Apply: copy the message, send it from your own mailbox, record the
 * reply, and confirm the role is open. The app sends nothing to the vendor.
 */
export function VendorContactCard({ jobId, onUnlockedChange }: VendorContactCardProps) {
  const [state, setState] = useState<VendorContact | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api<VendorContact>(`/requirements/${encodeURIComponent(jobId)}/vendor-contact`)
      .then((data) => {
        if (cancelled) return;
        setState(data);
        setSubject(data.sent_subject ?? data.template.subject);
        setBody(data.sent_body ?? data.template.body);
        onUnlockedChange(data.apply_unlocked);
      })
      .catch((err: unknown) => {
        if (!cancelled) setLoadError(message(err));
      });
    return () => {
      cancelled = true;
    };
    // The page passes a stable callback per requirement; reloading on it would loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  function apply(next: VendorContact) {
    setState(next);
    onUnlockedChange(next.apply_unlocked);
  }

  async function step(name: "emailed" | "replied" | "confirm", payload?: unknown) {
    setSending(true);
    setError(null);
    try {
      const next = await api<VendorContact>(
        `/requirements/${encodeURIComponent(jobId)}/vendor-contact/${name}`,
        { method: "POST", body: payload ?? {} },
      );
      apply(next);
      if (name === "replied") setNote("");
    } catch (err) {
      setError(message(err));
    } finally {
      setSending(false);
    }
  }

  async function copy() {
    if (!state) return;
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("could not copy. Select the text and copy it by hand.");
    }
  }

  if (loadError) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{loadError}</AlertDescription>
      </Alert>
    );
  }
  if (!state) return null;

  const current = stepIndex(state.status);
  const canSend = state.status === "not_contacted" || state.status === "emailed";

  return (
    <Card aria-labelledby="vendor-contact-title">
      <CardHeader>
        <CardTitle>
          <h2 id="vendor-contact-title">1. Contact the vendor</h2>
        </CardTitle>
        <CardDescription>Confirm the role is still open and the terms fit before you prepare a consultant.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <ol aria-label="Vendor steps" className="flex flex-wrap gap-2 text-xs">
          {VENDOR_STEPS.map((item, index) => (
            <li
              key={item.status}
              aria-current={index === current ? "step" : undefined}
              className={`rounded-full border px-3 py-1 ${index <= current ? "bg-muted font-medium" : "text-muted-foreground"}`}
            >
              {index < current ? <Check aria-hidden="true" className="mr-1 inline size-3" /> : null}
              {item.label}
            </li>
          ))}
        </ol>

        {error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}

        {canSend ? (
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              void step("emailed", { subject, body });
            }}
          >
            <label className="block text-sm font-medium" htmlFor="vendor-subject">
              Subject
            </label>
            <input
              id="vendor-subject"
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
              maxLength={300}
              required
            />
            <label className="block text-sm font-medium" htmlFor="vendor-body">
              Message
            </label>
            <textarea
              id="vendor-body"
              className={TEXTAREA}
              rows={5}
              value={body}
              onChange={(event) => setBody(event.target.value)}
              maxLength={5000}
              required
            />
            <p className="text-xs text-muted-foreground">
              Copy this into your own mailbox and send it to {state.vendor_email ?? "the vendor"}. Nothing goes to the vendor until
              you send it yourself.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" onClick={copy}>
                {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                {copied ? "Copied" : "Copy message"}
              </Button>
              <Button type="submit" disabled={sending || !state.vendor_email}>
                {state.status === "emailed" ? "Record a new send" : "Mark as sent"}
              </Button>
            </div>
            {!state.vendor_email ? <p className="text-xs text-muted-foreground">No vendor email on file, so this step cannot start.</p> : null}
          </form>
        ) : null}

        {state.status === "emailed" ? (
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              void step("replied", { note: note.trim() || null });
            }}
          >
            <label className="block text-sm font-medium" htmlFor="vendor-reply">
              Vendor reply (optional)
            </label>
            <textarea
              id="vendor-reply"
              className={TEXTAREA}
              rows={3}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              maxLength={1000}
              placeholder="Paste the key line of their reply"
            />
            <Button type="submit" variant="outline" disabled={sending}>
              Mark as replied
            </Button>
          </form>
        ) : null}

        {state.status === "replied" ? (
          <div className="space-y-2">
            {state.reply_note ? <p className="text-sm text-muted-foreground">Reply: {state.reply_note}</p> : null}
            <Button type="button" onClick={() => void step("confirm")} disabled={sending}>
              Confirm the role is open
            </Button>
          </div>
        ) : null}

        {state.status === "confirmed_open" ? (
          <p className="text-sm">Confirmed open. You can apply a consultant now.</p>
        ) : (
          <p className="text-xs text-muted-foreground">Apply unlocks after the vendor confirms the role is open.</p>
        )}
      </CardContent>
    </Card>
  );
}
