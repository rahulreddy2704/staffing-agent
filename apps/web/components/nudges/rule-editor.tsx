"use client";

import { LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { FormAlert } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import { CHANNEL_CHOICES, type Rule, type RuleChannel, type RulePreview } from "@/lib/nudges";
import { MAX_SMS_TEMPLATE, jobRefTitle, type JobRef } from "@/lib/outreach";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 font-mono text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";
const PREVIEW_DELAY_MS = 400;
const FIELDS = ["delay_hours", "max_repeats", "repeat_hours", "subject", "body"] as const;

interface PreviewState {
  key: string;
  result: RulePreview | null;
  error: string | null;
}

interface RuleEditorProps {
  /** The rule being edited; null keeps the sheet closed. */
  rule: Rule | null;
  jobs: JobRef[];
  variableHelp: Record<string, string>;
  onClose: () => void;
  onSaved: (rule: Rule) => void;
}

/** Edit a rule: when it fires, how often, the channel and (for candidate messages) the template, with a live preview. */
export function RuleEditor({ rule, jobs, variableHelp, onClose, onSaved }: RuleEditorProps) {
  return (
    <Sheet open={rule !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">{rule ? <EditorForm key={rule.id} rule={rule} jobs={jobs} variableHelp={variableHelp} onSaved={onSaved} /> : null}</SheetContent>
    </Sheet>
  );
}

function EditorForm({ rule, jobs, variableHelp, onSaved }: { rule: Rule; jobs: JobRef[]; variableHelp: Record<string, string>; onSaved: (rule: Rule) => void }) {
  const [delay, setDelay] = useState(String(rule.delay_hours));
  const [repeats, setRepeats] = useState(String(rule.max_repeats));
  const [gap, setGap] = useState(String(rule.repeat_hours));
  const [channel, setChannel] = useState<RuleChannel>(rule.channel);
  const [subject, setSubject] = useState(rule.subject ?? "");
  const [body, setBody] = useState(rule.body ?? "");
  const [jobId, setJobId] = useState("");
  const [preview, setPreview] = useState<PreviewState | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bodyRef = useRef<HTMLTextAreaElement>(null);
  const previewKey = JSON.stringify([channel, subject, body, jobId]);
  const ghosting = rule.trigger === "ghosting_risk";
  const [minRepeats, maxRepeats] = rule.repeats_range;

  // Preview a moment after typing stops; a response for older text is dropped.
  useEffect(() => {
    if (!rule.sends_messages) return;
    let current = true;
    const timer = window.setTimeout(() => {
      api<RulePreview>("/nudges/rules/preview", {
        method: "POST",
        body: { trigger: rule.trigger, channel, subject: subject || null, body, job_id: jobId || null },
      })
        .then((result) => current && setPreview({ key: previewKey, result, error: null }))
        .catch((err: unknown) => current && setPreview({ key: previewKey, result: null, error: err instanceof ApiError ? err.message : "The preview isn't available right now." }));
    }, PREVIEW_DELAY_MS);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [rule.trigger, rule.sends_messages, channel, subject, body, jobId, previewKey]);

  function insert(variable: string) {
    const element = bodyRef.current;
    const text = `{{${variable}}}`;
    const start = element?.selectionStart ?? body.length;
    const end = element?.selectionEnd ?? body.length;
    setBody(body.slice(0, start) + text + body.slice(end));
    window.requestAnimationFrame(() => {
      element?.focus();
      element?.setSelectionRange(start + text.length, start + text.length);
    });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    const fields: Record<string, unknown> = { delay_hours: Number(delay), max_repeats: Number(repeats), repeat_hours: Number(gap) };
    if (rule.sends_messages) Object.assign(fields, { channel, subject: subject.trim() || null, body });
    try {
      onSaved(await api<Rule>(`/nudges/rules/${encodeURIComponent(rule.id)}`, { method: "PATCH", body: fields }));
    } catch (err) {
      const result = formErrorsFrom(err, FIELDS);
      setError([result.form, ...Object.values(result.fields)].filter(Boolean).join(" "));
    } finally {
      setPending(false);
    }
  }

  const shown = preview && preview.key === previewKey ? preview : null;
  const [minDelay, maxDelay] = rule.delay_range;
  return (
    <form onSubmit={save} className="flex min-h-full flex-col gap-4" aria-label={`Edit ${rule.name}`}>
      <SheetHeader>
        <SheetTitle>{rule.name}</SheetTitle>
        <SheetDescription>{rule.description}</SheetDescription>
      </SheetHeader>
      <div className="space-y-5 px-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="space-y-1.5">
            <Label htmlFor="rule-delay">{rule.sends_messages || ghosting ? "Wait (hours)" : "After (hours)"}</Label>
            <Input id="rule-delay" type="number" min={minDelay} max={maxDelay} value={delay} onChange={(event) => setDelay(event.target.value)} required aria-describedby="rule-delay-hint" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="rule-repeats">{ghosting ? "Unanswered nudges" : "Up to (times)"}</Label>
            <Input id="rule-repeats" type="number" min={minRepeats} max={maxRepeats} value={repeats} onChange={(event) => setRepeats(event.target.value)} required disabled={minRepeats === maxRepeats} />
          </div>
          {maxRepeats > 1 && !ghosting ? (
            <div className="space-y-1.5">
              <Label htmlFor="rule-gap">Apart (hours)</Label>
              <Input id="rule-gap" type="number" min={1} max={720} value={gap} onChange={(event) => setGap(event.target.value)} required />
            </div>
          ) : null}
        </div>
        <p id="rule-delay-hint" className="text-xs text-muted-foreground">
          The wait counts {rule.delay_label}. {ghosting ? "A flag needs this many nudges with no reply." : ""}
        </p>

        {rule.sends_messages ? (
          <>
            <div className="space-y-1.5">
              <Label htmlFor="rule-channel">Send by</Label>
              <NativeSelect id="rule-channel" className="w-full" value={channel} onChange={(event) => setChannel(event.target.value as RuleChannel)}>
                {(Object.keys(CHANNEL_CHOICES) as RuleChannel[]).map((choice) => (
                  <NativeSelectOption key={choice} value={choice}>
                    {CHANNEL_CHOICES[choice]}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            {channel !== "sms" ? (
              <div className="space-y-1.5">
                <Label htmlFor="rule-subject">Email subject</Label>
                <Input id="rule-subject" value={subject} onChange={(event) => setSubject(event.target.value)} required maxLength={200} />
              </div>
            ) : null}
            <div className="space-y-1.5">
              <Label htmlFor="rule-body">Message</Label>
              <textarea ref={bodyRef} id="rule-body" value={body} onChange={(event) => setBody(event.target.value)} rows={5} required maxLength={5000} className={TEXTAREA} aria-describedby="rule-body-hint" />
              <p id="rule-body-hint" className="text-xs text-muted-foreground tabular-nums">
                {body.length} characters.{channel !== "email" ? ` Texts must stay under ${MAX_SMS_TEMPLATE}.` : ""} Opt-out wording, your postal address and an unsubscribe link are added for you, as in any outreach.
              </p>
            </div>
            <div className="space-y-2" role="group" aria-label="Variables">
              <p className="text-sm font-medium">Insert a variable</p>
              <ul className="grid gap-1 sm:grid-cols-2">
                {rule.variables.map((variable) => (
                  <li key={variable}>
                    <button type="button" onClick={() => insert(variable)} className="w-full rounded-md px-2 py-1 text-left text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">
                      <code className="text-xs">{`{{${variable}}}`}</code>
                      <span className="block text-xs text-muted-foreground">{variableHelp[variable] ?? ""}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            <section className="space-y-2 rounded-lg border bg-muted/30 p-3" aria-labelledby="rule-preview-title">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 id="rule-preview-title" className="text-sm font-medium">
                  Preview
                </h3>
                <NativeSelect size="sm" aria-label="Preview with" value={jobId} onChange={(event) => setJobId(event.target.value)}>
                  <NativeSelectOption value="">Sample job</NativeSelectOption>
                  {jobs.map((job) => (
                    <NativeSelectOption key={job.id} value={job.id}>
                      {jobRefTitle(job)}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </div>
              {shown === null ? (
                <p className="flex items-center gap-2 text-sm text-muted-foreground">
                  <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
                  Updating the preview…
                </p>
              ) : shown.error ? (
                <p className="text-sm text-muted-foreground">{shown.error}</p>
              ) : shown.result ? (
                <div className="space-y-2 text-sm" aria-live="polite">
                  {shown.result.text ? <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{shown.result.text.body}</p> : null}
                  {shown.result.problems.length ? (
                    <ul className="list-disc space-y-0.5 pl-5 text-destructive" aria-label="Problems">
                      {shown.result.problems.map((problem) => (
                        <li key={problem}>{problem}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ) : null}
            </section>
          </>
        ) : null}
        <FormAlert message={error} />
      </div>
      <SheetFooter>
        <Button type="submit" disabled={pending}>
          {pending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {pending ? "Saving…" : "Save rule"}
        </Button>
      </SheetFooter>
    </form>
  );
}
