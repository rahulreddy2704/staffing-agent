"use client";

import { LoaderCircle, Send } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { ContactPlanView } from "@/components/outreach/contact-plan";
import { TemplateSelect, chosenTemplate } from "@/components/outreach/template-select";
import { useTemplates } from "@/components/outreach/use-polled";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { CHANNEL_MODES, DEFAULT_CONTACT, MAX_CONTACT, sendableSummary, type ChannelMode, type ContactPlan, type ContactRequest } from "@/lib/outreach";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

/**
 * "Contact top N" for a job: choose how, review the plan (a dry run that says who gets a text,
 * who gets an email and who is skipped), then send it with one click. `onQueued` gets what was
 * actually queued.
 */
export function ContactTopSheet({ jobId, open, onClose, onQueued }: { jobId: string; open: boolean; onClose: () => void; onQueued: (plan: ContactPlan) => void }) {
  // Stays open while it's sending, so the result isn't lost behind a closed sheet.
  const [sending, setSending] = useState(false);
  return (
    <Sheet open={open} onOpenChange={(next) => (next || sending ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">{open ? <ContactTopFlow jobId={jobId} onQueued={onQueued} onSending={setSending} /> : null}</SheetContent>
    </Sheet>
  );
}

function ContactTopFlow({ jobId, onQueued, onSending }: { jobId: string; onQueued: (plan: ContactPlan) => void; onSending: (sending: boolean) => void }) {
  const templates = useTemplates();
  const [mode, setMode] = useState<ChannelMode>("auto");
  const [topN, setTopN] = useState(String(DEFAULT_CONTACT));
  const [personalize, setPersonalize] = useState(true);
  const [smsTemplate, setSmsTemplate] = useState<string | null>(null);
  const [emailTemplate, setEmailTemplate] = useState<string | null>(null);
  const [plan, setPlan] = useState<ContactPlan | null>(null);
  const [busy, setBusy] = useState<"review" | "send" | null>(null);
  useEffect(() => onSending(busy === "send"), [busy, onSending]);
  const [error, setError] = useState<string | null>(null);
  const texts = mode !== "email";
  const emails = mode !== "sms";

  function request(dryRun: boolean): ContactRequest {
    return {
      channel: mode,
      top_n: Number(topN),
      personalize,
      dry_run: dryRun,
      sms_template_id: texts ? chosenTemplate(smsTemplate) : undefined,
      email_template_id: emails ? chosenTemplate(emailTemplate) : undefined,
    };
  }

  async function run(kind: "review" | "send") {
    setBusy(kind);
    setError(null);
    try {
      const result = await api<ContactPlan>(`/jobs/${encodeURIComponent(jobId)}/outreach`, { method: "POST", body: request(kind === "review") });
      if (kind === "review") setPlan(result);
      else onQueued(result);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(null);
    }
  }

  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run("review");
  }

  const errorLine = error ? (
    <p role="alert" className="text-sm text-destructive">
      {error}
    </p>
  ) : null;

  if (plan) {
    const sendable = plan.counts.sms + plan.counts.email;
    return (
      <div className="flex min-h-full flex-col gap-4">
        <SheetHeader>
          <SheetTitle>Contact top matches</SheetTitle>
          <SheetDescription>
            {sendable
              ? `Review before sending. Ready to go: ${sendableSummary(plan.counts)}. Nothing has been sent yet.`
              : "None of these candidates can be contacted. The reasons are listed."}
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4">
          <ContactPlanView plan={plan} />
          {errorLine}
        </div>
        <SheetFooter>
          <Button onClick={() => run("send")} disabled={busy !== null || sendable === 0}>
            {busy === "send" ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <Send aria-hidden="true" />}
            {busy === "send" ? "Sending…" : `Send to ${sendable}`}
          </Button>
          <Button
            variant="ghost"
            disabled={busy !== null}
            onClick={() => {
              setPlan(null);
              setError(null);
            }}
          >
            Change options
          </Button>
        </SheetFooter>
      </div>
    );
  }

  return (
    <form onSubmit={review} className="flex min-h-full flex-col gap-4" aria-label="Contact top matches">
      <SheetHeader>
        <SheetTitle>Contact top matches</SheetTitle>
        <SheetDescription>Message the top new and shortlisted candidates at once. You&apos;ll see who gets what before anything is sent.</SheetDescription>
      </SheetHeader>
      <div className="space-y-5 px-4">
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Send by</legend>
          {CHANNEL_MODES.map((item) => (
            <label key={item.id} className="flex items-start gap-2 text-sm">
              <input type="radio" name="contact-mode" value={item.id} checked={mode === item.id} onChange={() => setMode(item.id)} className="mt-0.5 size-4 accent-primary" />
              <span>
                {item.label}
                <span className="block text-muted-foreground">{item.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <div className="space-y-1.5">
          <Label htmlFor="contact-top-n">How many</Label>
          <Input id="contact-top-n" type="number" inputMode="numeric" min={1} max={MAX_CONTACT} step={1} value={topN} onChange={(event) => setTopN(event.target.value)} required className="w-28" aria-describedby="contact-top-n-hint" />
          <p id="contact-top-n-hint" className="text-xs text-muted-foreground">
            The top ranked, up to {MAX_CONTACT}. Anyone already contacted about this job is skipped.
          </p>
        </div>
        {texts ? <TemplateSelect id="contact-sms-template" channel="sms" templates={templates.data} value={smsTemplate} onChange={setSmsTemplate} /> : null}
        {emails ? <TemplateSelect id="contact-email-template" channel="email" templates={templates.data} value={emailTemplate} onChange={setEmailTemplate} /> : null}
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" checked={personalize} onChange={(event) => setPersonalize(event.target.checked)} className="mt-0.5 size-4 accent-primary" />
          <span>
            AI personal note
            <span className="block text-muted-foreground">Adds one line about each candidate&apos;s matching experience where the template has {"{{personal_note}}"}.</span>
          </span>
        </label>
        {errorLine}
      </div>
      <SheetFooter>
        <Button type="submit" disabled={busy !== null}>
          {busy === "review" ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {busy === "review" ? "Checking…" : "Review"}
        </Button>
      </SheetFooter>
    </form>
  );
}
