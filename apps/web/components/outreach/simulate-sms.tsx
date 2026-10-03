"use client";

import { FlaskConical, LoaderCircle } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";

/**
 * Development only (the console SMS backend): pretend a candidate texted the agency. Texts are
 * logged, not sent, so this is how a candidate's reply is faked locally.
 */
export function SimulateSms({ onReceived }: { onReceived: () => void }) {
  const [from, setFrom] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api<void>("/outreach/dev/inbound-sms", { method: "POST", body: { from_number: from.trim(), body: body.trim() } });
      setBody("");
      setNotice("Received. It shows up in the list in a moment.");
      onReceived();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="rounded-xl border border-dashed bg-card p-4 text-sm">
      <summary className="flex cursor-pointer items-center gap-2 font-medium">
        <FlaskConical className="size-4" aria-hidden="true" />
        Simulate an incoming text
      </summary>
      <form onSubmit={submit} className="mt-3 space-y-3" aria-label="Simulate an incoming text">
        <p className="text-muted-foreground">Development only: texts are logged, not sent. Use this to fake a candidate&apos;s reply.</p>
        <div className="space-y-1.5">
          <Label htmlFor="simulate-from">From number</Label>
          <Input id="simulate-from" type="tel" value={from} onChange={(event) => setFrom(event.target.value)} required maxLength={30} placeholder="(214) 555-0111" />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="simulate-body">Their text</Label>
          <Input id="simulate-body" value={body} onChange={(event) => setBody(event.target.value)} required maxLength={1600} />
        </div>
        {error ? (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p role="status" className="text-green-700 dark:text-green-500">
            {notice}
          </p>
        ) : null}
        <Button type="submit" variant="outline" size="sm" disabled={busy}>
          {busy ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          Receive it
        </Button>
      </form>
    </details>
  );
}
