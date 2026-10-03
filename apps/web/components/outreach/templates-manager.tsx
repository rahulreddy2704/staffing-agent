"use client";

import { LoaderCircle, Plus } from "lucide-react";
import { useState } from "react";

import { ChannelIcon } from "@/components/outreach/badges";
import { TemplateEditor, type TemplateDraft } from "@/components/outreach/template-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import type { Channel, JobRef, MessageTemplate } from "@/lib/outreach";

const GROUPS: { channel: Channel; title: string }[] = [
  { channel: "sms", title: "Texts" },
  { channel: "email", title: "Emails" },
];

function TemplateItem({
  template,
  canManage,
  busy,
  onEdit,
  onCopy,
  onDefault,
  onArchive,
}: {
  template: MessageTemplate;
  canManage: boolean;
  busy: boolean;
  onEdit: () => void;
  onCopy: () => void;
  onDefault: (value: boolean) => void;
  onArchive: () => void;
}) {
  return (
    <li className="space-y-2 py-3" aria-label={template.name}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{template.name}</span>
          {template.is_default ? <Badge variant="secondary">Default</Badge> : null}
          {template.built_in ? <Badge variant="outline">Built-in</Badge> : null}
        </p>
        {canManage ? (
          <span className="flex flex-wrap gap-1">
            {template.built_in ? (
              <Button size="sm" variant="ghost" onClick={onCopy} disabled={busy}>
                Make a copy
              </Button>
            ) : (
              <>
                <Button size="sm" variant="ghost" onClick={onEdit} disabled={busy} aria-label={`Edit ${template.name}`}>
                  Edit
                </Button>
                <Button size="sm" variant="ghost" onClick={() => onDefault(!template.is_default)} disabled={busy}>
                  {template.is_default ? "Stop using as default" : "Make default"}
                </Button>
                <Button size="sm" variant="ghost" onClick={onArchive} disabled={busy} aria-label={`Archive ${template.name}`}>
                  Archive
                </Button>
              </>
            )}
          </span>
        ) : null}
      </div>
      {template.subject ? <p className="text-sm [overflow-wrap:anywhere]">Subject: {template.subject}</p> : null}
      <p className="line-clamp-3 text-sm whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere]">{template.body}</p>
      {template.built_in ? <p className="text-xs text-muted-foreground">Used until you make one of your own the default. It can&apos;t be edited; make a copy instead.</p> : null}
    </li>
  );
}

/** The agency's message templates by channel. Owners and admins add, edit and archive them. */
export function TemplatesManager({ initial, canManage, jobs }: { initial: MessageTemplate[]; canManage: boolean; jobs: JobRef[] }) {
  const [templates, setTemplates] = useState(initial);
  const [draft, setDraft] = useState<TemplateDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(task: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await task();
      setTemplates(await api<MessageTemplate[]>("/outreach/templates"));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const path = (template: MessageTemplate) => `/outreach/templates/${encodeURIComponent(template.id ?? "")}`;

  return (
    <section aria-labelledby="templates-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="templates-title">Templates</h2>
          </CardTitle>
          <CardDescription>The default for each channel is used unless someone picks another when sending.</CardDescription>
          {canManage ? (
            <CardAction>
              <Button size="sm" variant="outline" onClick={() => setDraft({ id: null, name: "", channel: "sms", subject: null, body: "", is_default: false })}>
                <Plus aria-hidden="true" />
                New template
              </Button>
            </CardAction>
          ) : null}
        </CardHeader>
        <CardContent className="space-y-6">
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
          {busy ? (
            <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              Saving…
            </p>
          ) : null}
          {GROUPS.map((group) => {
            const items = templates.filter((template) => template.channel === group.channel);
            return (
              <div key={group.channel} className="space-y-1">
                <h3 className="flex items-center gap-2 text-sm font-semibold">
                  <ChannelIcon channel={group.channel} />
                  {group.title}
                </h3>
                {items.length ? (
                  <ul className="divide-y" aria-label={`${group.title} templates`}>
                    {items.map((template) => (
                      <TemplateItem
                        key={template.id ?? `built-in-${template.channel}`}
                        template={template}
                        canManage={canManage}
                        busy={busy}
                        onEdit={() => setDraft(template)}
                        onCopy={() => setDraft({ id: null, name: `${template.name} (copy)`, channel: template.channel, subject: template.subject, body: template.body, is_default: false })}
                        onDefault={(value) => act(() => api(path(template), { method: "PATCH", body: { is_default: value } }))}
                        onArchive={() => {
                          if (window.confirm(`Archive the template "${template.name}"? Messages already sent keep their text.`)) void act(() => api(path(template), { method: "DELETE" }));
                        }}
                      />
                    ))}
                  </ul>
                ) : (
                  <p className="py-2 text-sm text-muted-foreground">No templates yet.</p>
                )}
              </div>
            );
          })}
        </CardContent>
      </Card>
      <TemplateEditor
        draft={draft}
        jobs={jobs}
        onClose={() => setDraft(null)}
        onSaved={() => {
          setDraft(null);
          void act(() => Promise.resolve());
        }}
      />
    </section>
  );
}
