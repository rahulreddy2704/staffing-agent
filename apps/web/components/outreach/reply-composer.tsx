"use client";

import { LoaderCircle, Send } from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import type { Channel, OutreachMessage } from "@/lib/outreach";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50";

/** Write back in a conversation. `blocked` (the API's reason) turns it off. */
export function ReplyComposer({ threadId, channel, blocked, onSent }: { threadId: string; channel: Channel; blocked: string | null; onSent: () => void }) {
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const disabled = blocked !== null;

  async function send() {
    if (!body.trim() || sending || disabled) return;
    setSending(true);
    setError(null);
    try {
      await api<OutreachMessage>(`/inbox/threads/${encodeURIComponent(threadId)}/messages`, {
        method: "POST",
        body: { body: body.trim(), subject: channel === "email" ? subject.trim() || null : null },
      });
      setBody("");
      setSubject("");
      onSent();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setSending(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send();
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void send();
    }
  }

  return (
    <form onSubmit={submit} className="space-y-2 border-t pt-3" aria-label="Reply">
      {blocked ? (
        <p className="rounded-md bg-muted/60 p-2 text-sm text-muted-foreground" role="note">
          {blocked}
        </p>
      ) : null}
      {channel === "email" ? (
        <div className="space-y-1.5">
          <Label htmlFor="reply-subject">Subject (optional)</Label>
          <Input id="reply-subject" value={subject} onChange={(event) => setSubject(event.target.value)} maxLength={200} disabled={disabled} placeholder="Re: the last subject" />
        </div>
      ) : null}
      <div className="space-y-1.5">
        <Label htmlFor="reply-body">{channel === "sms" ? "Text message" : "Message"}</Label>
        <textarea id="reply-body" value={body} onChange={(event) => setBody(event.target.value)} onKeyDown={onKey} rows={3} maxLength={5000} required disabled={disabled} className={TEXTAREA} />
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">{disabled ? null : "Ctrl+Enter to send."}</p>
        <Button type="submit" disabled={disabled || sending || !body.trim()}>
          {sending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <Send aria-hidden="true" />}
          {sending ? "Sending…" : "Send"}
        </Button>
      </div>
    </form>
  );
}
