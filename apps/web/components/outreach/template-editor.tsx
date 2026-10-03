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
import {
  CHANNEL_LABELS,
  MAX_EMAIL_TEMPLATE,
  MAX_SMS_TEMPLATE,
  TEMPLATE_VARIABLES,
  jobRefTitle,
  type Channel,
  type JobRef,
  type MessageTemplate,
  type TemplatePreview,
} from "@/lib/outreach";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 font-mono text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";
const PREVIEW_DELAY_MS = 400;
const FIELDS = ["name", "subject", "body"] as const;

/** What the editor opens with: an existing template (edit), or a starting point (new). */
export interface TemplateDraft {
  id: string | null;
  name: string;
  channel: Channel;
  subject: string | null;
  body: string;
  is_default: boolean;
}

interface PreviewState {
  key: string;
  result: TemplatePreview | null;
  error: string | null;
}

/** Create or edit a template, with the variables to insert and a live preview. */
export function TemplateEditor({ draft, jobs, onClose, onSaved }: { draft: TemplateDraft | null; jobs: JobRef[]; onClose: () => void; onSaved: () => void }) {
  return (
    <Sheet open={draft !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">{draft ? <EditorForm key={draft.id ?? "new"} draft={draft} jobs={jobs} onSaved={onSaved} /> : null}</SheetContent>
    </Sheet>
  );
}

function EditorForm({ draft, jobs, onSaved }: { draft: TemplateDraft; jobs: JobRef[]; onSaved: () => void }) {
  const [name, setName] = useState(draft.name);
  const [channel, setChannel] = useState<Channel>(draft.channel);
  const [subject, setSubject] = useState(draft.subject ?? "");
  const [body, setBody] = useState(draft.body);
  const [isDefault, setIsDefault] = useState(draft.is_default);
  const [jobId, setJobId] = useState("");
  const [preview, setPreview] = useState<PreviewState | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bodyRef = useRef<HTMLTextAreaElement>(null);
  const editing = draft.id !== null;
  const max = channel === "sms" ? MAX_SMS_TEMPLATE : MAX_EMAIL_TEMPLATE;
  const previewSubject = channel === "email" ? subject : "";
  const previewKey = JSON.stringify([channel, previewSubject, body, jobId]);

  // Preview a moment after typing stops; a response for older text is dropped.
  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      api<TemplatePreview>("/outreach/templates/preview", {
        method: "POST",
        body: { channel, subject: previewSubject || null, body, job_id: jobId || null },
      })
        .then((result) => current && setPreview({ key: previewKey, result, error: null }))
        .catch((err: unknown) => current && setPreview({ key: previewKey, result: null, error: err instanceof ApiError ? err.message : "The preview isn't available right now." }));
    }, PREVIEW_DELAY_MS);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [channel, previewSubject, body, jobId, previewKey]);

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
    const fields = { name: name.trim(), subject: channel === "email" ? subject.trim() || null : null, body, is_default: isDefault };
    try {
      if (draft.id) await api<MessageTemplate>(`/outreach/templates/${encodeURIComponent(draft.id)}`, { method: "PATCH", body: fields });
      else await api<MessageTemplate>("/outreach/templates", { method: "POST", body: { ...fields, channel } });
      onSaved();
    } catch (err) {
      const result = formErrorsFrom(err, FIELDS);
      setError([result.form, ...Object.values(result.fields)].filter(Boolean).join(" "));
    } finally {
      setPending(false);
    }
  }

  const shown = preview && preview.key === previewKey ? preview : null;
  return (
    <form onSubmit={save} className="flex min-h-full flex-col gap-4" aria-label={editing ? "Edit template" : "New template"}>
      <SheetHeader>
        <SheetTitle>{editing ? `Edit ${draft.name}` : "New template"}</SheetTitle>
        <SheetDescription>Use variables for what changes with each candidate and job. Compliance text (how to opt out, your postal address) is added for you.</SheetDescription>
      </SheetHeader>
      <div className="space-y-5 px-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="template-name">Name</Label>
            <Input id="template-name" value={name} onChange={(event) => setName(event.target.value)} required maxLength={100} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="template-channel">Channel</Label>
            <NativeSelect id="template-channel" className="w-full" value={channel} onChange={(event) => setChannel(event.target.value as Channel)} disabled={editing}>
              <NativeSelectOption value="sms">{CHANNEL_LABELS.sms}</NativeSelectOption>
              <NativeSelectOption value="email">{CHANNEL_LABELS.email}</NativeSelectOption>
            </NativeSelect>
          </div>
        </div>
        {channel === "email" ? (
          <div className="space-y-1.5">
            <Label htmlFor="template-subject">Subject</Label>
            <Input id="template-subject" value={subject} onChange={(event) => setSubject(event.target.value)} required maxLength={200} />
          </div>
        ) : null}
        <div className="space-y-1.5">
          <Label htmlFor="template-body">Message</Label>
          <textarea ref={bodyRef} id="template-body" value={body} onChange={(event) => setBody(event.target.value)} rows={channel === "sms" ? 5 : 10} required maxLength={max} className={TEXTAREA} aria-describedby="template-body-hint" />
          <p id="template-body-hint" className="text-xs text-muted-foreground tabular-nums">
            {body.length} / {max} characters.
            {channel === "sms" ? ` Keep texts under ${MAX_SMS_TEMPLATE} characters; the first text in a conversation also gets your agency's name and "Reply STOP to opt out."` : " Your postal address and an unsubscribe link are added at the end."}
          </p>
        </div>
        <div className="space-y-2" role="group" aria-label="Variables">
          <p className="text-sm font-medium">Insert a variable</p>
          <ul className="grid gap-1 sm:grid-cols-2">
            {TEMPLATE_VARIABLES.map((variable) => (
              <li key={variable.name}>
                <button type="button" onClick={() => insert(variable.name)} className="w-full rounded-md px-2 py-1 text-left text-sm outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50">
                  <code className="text-xs">{`{{${variable.name}}}`}</code>
                  <span className="block text-xs text-muted-foreground">{variable.help}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={isDefault} onChange={(event) => setIsDefault(event.target.checked)} className="size-4 accent-primary" />
          Use as the default {channel === "sms" ? "text" : "email"}
        </label>

        <section className="space-y-2 rounded-lg border bg-muted/30 p-3" aria-labelledby="template-preview-title">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="template-preview-title" className="text-sm font-medium">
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
              {shown.result.subject ? <p className="font-medium [overflow-wrap:anywhere]">{shown.result.subject}</p> : null}
              {shown.result.body ? <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{shown.result.body}</p> : null}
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
        <FormAlert message={error} />
      </div>
      <SheetFooter>
        <Button type="submit" disabled={pending}>
          {pending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {pending ? "Saving…" : editing ? "Save template" : "Add template"}
        </Button>
      </SheetFooter>
    </form>
  );
}
