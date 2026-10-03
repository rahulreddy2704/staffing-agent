"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { api, formErrorsFrom } from "@/lib/api";
import type { PrescreenSettings } from "@/lib/prescreen";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50";
const TOLERANCES = [0, 5, 10, 15, 20, 25, 30, 50];
const DAYS = [1, 3, 7, 14, 30];
const MAX_QUESTIONS = 5;

function Check({ id, label, hint, checked, onChange }: { id: string; label: string; hint: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <div className="flex items-start gap-2.5">
      <input id={id} type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} aria-describedby={`${id}-hint`} className="mt-0.5 size-4 accent-primary" />
      <div>
        <Label htmlFor={id}>{label}</Label>
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </p>
      </div>
    </div>
  );
}

/** The agency's pre-screen: its own questions and the knockout rules. Owners and admins edit. */
export function PrescreenSettingsForm({ initial, canManage }: { initial: PrescreenSettings; canManage: boolean }) {
  const [autoSend, setAutoSend] = useState(initial.auto_send);
  const [questions, setQuestions] = useState(initial.questions.join("\n"));
  const [tolerance, setTolerance] = useState(initial.rate_tolerance_pct);
  const [noAuth, setNoAuth] = useState(initial.knockout_no_work_auth);
  const [sponsorship, setSponsorship] = useState(initial.knockout_sponsorship);
  const [days, setDays] = useState(initial.link_days);
  const [pending, setPending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const lines = questions
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setFormError(null);
    setNotice(null);
    try {
      const saved = await api<PrescreenSettings>("/prescreen/settings", {
        method: "PATCH",
        body: { auto_send: autoSend, questions: lines, rate_tolerance_pct: tolerance, knockout_no_work_auth: noAuth, knockout_sponsorship: sponsorship, link_days: days },
      });
      setQuestions(saved.questions.join("\n"));
      setNotice("Saved.");
    } catch (err) {
      setFormError(formErrorsFrom(err, []).form ?? "Couldn't save the settings.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Pre-screen</h2>
        </CardTitle>
        <CardDescription>
          When a candidate replies that they&apos;re interested, they get a link to a short chat: interest and start date, rate, work authorization, location, 3 to 5 questions on the job&apos;s
          must-haves, and the right to represent. {canManage ? "These settings apply to everyone in your agency." : "Only owners and admins can change these."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={save} aria-label="Pre-screen settings">
          <fieldset disabled={!canManage || pending} className="space-y-5">
            <Check id="auto_send" label="Send the link automatically" hint="By the channel they replied on, under the same consent and opt-out rules as any message." checked={autoSend} onChange={setAutoSend} />
            <div className="space-y-1.5">
              <Label htmlFor="questions">Your own questions</Label>
              <textarea id="questions" value={questions} onChange={(event) => setQuestions(event.target.value)} rows={4} className={TEXTAREA} aria-describedby="questions-hint" />
              <p id="questions-hint" className="text-xs text-muted-foreground">
                One per line, up to {MAX_QUESTIONS}, asked before the right to represent. They&apos;re shown to the recruiter but not scored.
                {lines.length > MAX_QUESTIONS ? <span className="block text-destructive">That&apos;s {lines.length}; keep it to {MAX_QUESTIONS}.</span> : null}
              </p>
            </div>
            <fieldset className="space-y-3">
              <legend className="text-sm font-medium">Knockouts</legend>
              <p className="text-xs text-muted-foreground">A knockout closes the chat politely and flags it for the recruiter. Rules decide them, never the AI.</p>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Label htmlFor="rate_tolerance_pct">A rate more than</Label>
                <NativeSelect id="rate_tolerance_pct" value={tolerance} onChange={(event) => setTolerance(Number(event.target.value))}>
                  {TOLERANCES.map((value) => (
                    <NativeSelectOption key={value} value={value}>
                      {value}%
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
                <span>above the job&apos;s max</span>
              </div>
              <Check id="knockout_no_work_auth" label="No US work authorization" hint="The candidate says they aren't authorized to work in the US." checked={noAuth} onChange={setNoAuth} />
              <Check id="knockout_sponsorship" label="Needs visa sponsorship" hint="Off by default: it's flagged for the recruiter instead." checked={sponsorship} onChange={setSponsorship} />
            </fieldset>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Label htmlFor="link_days">Links work for</Label>
              <NativeSelect id="link_days" value={days} onChange={(event) => setDays(Number(event.target.value))}>
                {DAYS.map((value) => (
                  <NativeSelectOption key={value} value={value}>
                    {value} {value === 1 ? "day" : "days"}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
          </fieldset>
          {canManage ? (
            <div className="mt-5 space-y-3">
              <FormAlert message={formError} />
              {notice ? (
                <p role="status" className="text-sm text-green-700 dark:text-green-500">
                  {notice}
                </p>
              ) : null}
              <SubmitButton pending={pending} pendingLabel="Saving…" disabled={lines.length > MAX_QUESTIONS}>
                Save pre-screen settings
              </SubmitButton>
            </div>
          ) : null}
        </form>
      </CardContent>
    </Card>
  );
}
