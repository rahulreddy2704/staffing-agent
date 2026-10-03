"use client";

import { CircleCheck, LoaderCircle, Send, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { TemplateSelect, chosenTemplate } from "@/components/outreach/template-select";
import { useTemplates } from "@/components/outreach/use-polled";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { formatPhone } from "@/lib/candidates";
import { formatDateTime } from "@/lib/format";
import type { Match, MatchCandidate } from "@/lib/matching";
import { CHANNEL_LABELS, threadHref, type Channel, type Draft, type OutreachMessage } from "@/lib/outreach";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

/** Where a message on each channel would go, and what might stop it (the API decides). */
function channelNote(candidate: MatchCandidate, channel: Channel): string {
  if (channel === "sms") {
    if (!candidate.phone) return "No phone number on file.";
    return candidate.sms_opt_in ? formatPhone(candidate.phone) : `${formatPhone(candidate.phone)}. No consent to text messages on file.`;
  }
  if (candidate.email_opt_out) return "Opted out of email.";
  return candidate.email ?? "No email address on file.";
}

/** One message to one matched candidate: draft it from a template, edit it, send it. */
export function MessageSheet({ match, onClose, onSent }: { match: Match | null; onClose: () => void; onSent: () => void }) {
  return (
    <Sheet open={match !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">{match ? <MessageFlow key={match.id} match={match} onSent={onSent} onClose={onClose} /> : null}</SheetContent>
    </Sheet>
  );
}

function MessageFlow({ match, onSent, onClose }: { match: Match; onSent: () => void; onClose: () => void }) {
  const { candidate } = match;
  const templates = useTemplates();
  const [channel, setChannel] = useState<Channel>(candidate.phone && candidate.sms_opt_in ? "sms" : "email");
  const [template, setTemplate] = useState<string | null>(null);
  const [personalize, setPersonalize] = useState(true);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState<"draft" | "send" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<OutreachMessage | null>(null);
  const path = `/matches/${encodeURIComponent(match.id)}/outreach`;

  async function run(kind: "draft" | "send", task: () => Promise<void>) {
    setBusy(kind);
    setError(null);
    try {
      await task();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(null);
    }
  }

  function writeDraft() {
    void run("draft", async () => {
      setDraft(await api<Draft>(`${path}/draft`, { method: "POST", body: { channel, template_id: chosenTemplate(template), personalize } }));
    });
  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    void run("send", async () => {
      const body = { channel, template_id: chosenTemplate(template), subject: channel === "email" ? draft.subject : null, body: draft.body, personalize };
      setSent(await api<OutreachMessage>(path, { method: "POST", body }));
      onSent();
    });
  }

  if (sent) {
    return (
      <>
        <SheetHeader>
          <SheetTitle>{sent.channel === "sms" ? "Text queued" : "Email queued"}</SheetTitle>
          <SheetDescription>Replies come back to the Inbox.</SheetDescription>
        </SheetHeader>
        <p className="flex items-start gap-2 px-4 text-sm" role="status">
          <CircleCheck className="size-5 shrink-0 text-green-600" aria-hidden="true" />
          {sent.status === "scheduled" && sent.send_after
            ? `Held until ${formatDateTime(sent.send_after)}, when quiet hours end for ${candidate.full_name}.`
            : `It goes out to ${candidate.full_name} in a moment.`}
        </p>
        <SheetFooter>
          <Button asChild>
            <Link href={threadHref(sent.thread_id)}>Open the conversation</Link>
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
        </SheetFooter>
      </>
    );
  }

  const channelChanged = (next: Channel) => {
    setChannel(next);
    setTemplate(null);
    setDraft(null);
  };

  return (
    <form onSubmit={send} className="flex min-h-full flex-col gap-4" aria-label="Send a message">
      <SheetHeader>
        <SheetTitle>Message {candidate.full_name}</SheetTitle>
        <SheetDescription>Write a draft from a template, change anything you like, then send. Replies come back to the Inbox.</SheetDescription>
      </SheetHeader>
      <div className="space-y-5 px-4">
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Send by</legend>
          {(["sms", "email"] as const).map((item) => (
            <label key={item} className="flex items-start gap-2 text-sm">
              <input type="radio" name="message-channel" value={item} checked={channel === item} onChange={() => channelChanged(item)} className="mt-0.5 size-4 accent-primary" />
              <span>
                {CHANNEL_LABELS[item]}
                <span className="block text-muted-foreground [overflow-wrap:anywhere]">{channelNote(candidate, item)}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <TemplateSelect
          id="message-template"
          channel={channel}
          templates={templates.data}
          value={template}
          onChange={(value) => {
            setTemplate(value);
            setDraft(null);
          }}
        />
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" checked={personalize} onChange={(event) => setPersonalize(event.target.checked)} className="mt-0.5 size-4 accent-primary" />
          <span>
            AI personal note
            <span className="block text-muted-foreground">One line about {candidate.full_name}&apos;s matching experience, where the template has {"{{personal_note}}"}.</span>
          </span>
        </label>
        <Button type="button" variant={draft ? "outline" : "default"} onClick={writeDraft} disabled={busy !== null}>
          {busy === "draft" ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {busy === "draft" ? "Writing…" : draft ? "Write it again" : "Write the draft"}
        </Button>

        {draft ? (
          <div className="space-y-4 border-t pt-4">
            {draft.personalized ? (
              <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
                <Sparkles className="size-4" aria-hidden="true" />
                Includes an AI note. Check it before sending.
              </p>
            ) : null}
            {channel === "email" ? (
              <div className="space-y-1.5">
                <Label htmlFor="message-subject">Subject</Label>
                <Input id="message-subject" value={draft.subject ?? ""} onChange={(event) => setDraft({ ...draft, subject: event.target.value })} required maxLength={200} />
              </div>
            ) : null}
            <div className="space-y-1.5">
              <Label htmlFor="message-body">Message</Label>
              <textarea
                id="message-body"
                value={draft.body}
                onChange={(event) => setDraft({ ...draft, body: event.target.value })}
                rows={channel === "sms" ? 5 : 12}
                required
                maxLength={5000}
                className={TEXTAREA}
                aria-describedby="message-body-hint"
              />
              <p id="message-body-hint" className="text-xs text-muted-foreground">
                {channel === "sms"
                  ? `${draft.body.length} characters. The first text in a conversation also names your agency and says how to opt out.`
                  : "Your agency's postal address and an unsubscribe link are added at the end."}
              </p>
            </div>
          </div>
        ) : null}
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
      </div>
      <SheetFooter>
        <Button type="submit" disabled={busy !== null || !draft}>
          {busy === "send" ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <Send aria-hidden="true" />}
          {busy === "send" ? "Sending…" : channel === "sms" ? "Send text" : "Send email"}
        </Button>
      </SheetFooter>
    </form>
  );
}
