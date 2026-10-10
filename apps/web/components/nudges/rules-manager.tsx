"use client";

import { LoaderCircle } from "lucide-react";
import { useState } from "react";

import { RuleEditor } from "@/components/nudges/rule-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { CHANNEL_CHOICES, hoursText, type Rule, type Rules } from "@/lib/nudges";
import type { JobRef } from "@/lib/outreach";

function summary(rule: Rule): string {
  if (rule.trigger === "ghosting_risk") return `Flag after ${rule.max_repeats} unanswered ${rule.max_repeats === 1 ? "nudge" : "nudges"}, ${hoursText(rule.delay_hours)} after the last one.`;
  if (!rule.sends_messages) return `Remind you after ${hoursText(rule.delay_hours)} with no news${rule.max_repeats > 1 ? `, up to ${rule.max_repeats} times` : ""}.`;
  const times = rule.max_repeats > 1 ? `, up to ${rule.max_repeats} times ${hoursText(rule.repeat_hours)} apart` : "";
  const when = rule.delay_hours === 0 ? "At 9 am on the start day" : `${hoursText(rule.delay_hours)} ${rule.delay_label.replace(/^hours /, "")}`;
  return `${when}${times}. ${CHANNEL_CHOICES[rule.channel]}.`;
}

/** The agency's follow-up rules. Owners and admins edit them; everyone else reads. */
export function RulesManager({ initial, canManage, jobs }: { initial: Rules; canManage: boolean; jobs: JobRef[] }) {
  const [rules, setRules] = useState(initial);
  const [editing, setEditing] = useState<Rule | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle(rule: Rule) {
    setBusy(true);
    setError(null);
    try {
      const saved = await api<Rule>(`/nudges/rules/${encodeURIComponent(rule.id)}`, { method: "PATCH", body: { enabled: !rule.enabled } });
      setRules((current) => ({ ...current, items: current.items.map((item) => (item.id === saved.id ? saved : item)) }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="rules-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="rules-title">Rules</h2>
          </CardTitle>
          <CardDescription>
            A rule starts counting from the moment it&apos;s switched on; it never goes back to messages sent before.
            {canManage ? "" : " Only owners and admins can change them."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {error ? (
            <p role="alert" className="pb-2 text-sm text-destructive">
              {error}
            </p>
          ) : null}
          {busy ? (
            <p role="status" className="flex items-center gap-2 pb-2 text-sm text-muted-foreground">
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              Saving…
            </p>
          ) : null}
          <ul className="divide-y" aria-label="Follow-up rules">
            {rules.items.map((rule) => (
              <li key={rule.id} className="space-y-1.5 py-4" aria-label={rule.name}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{rule.name}</span>
                    <Badge variant={rule.enabled ? "secondary" : "outline"} className="font-normal">
                      {rule.enabled ? "On" : "Off"}
                    </Badge>
                    <Badge variant="outline" className="font-normal">
                      {rule.sends_messages ? "Texts or emails the candidate" : "A task for you"}
                    </Badge>
                  </p>
                  {canManage ? (
                    <span className="flex gap-1">
                      <Button size="sm" variant="ghost" onClick={() => toggle(rule)} disabled={busy} aria-label={`${rule.enabled ? "Turn off" : "Turn on"} ${rule.name}`}>
                        {rule.enabled ? "Turn off" : "Turn on"}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setEditing(rule)} disabled={busy} aria-label={`Edit ${rule.name}`}>
                        Edit
                      </Button>
                    </span>
                  ) : null}
                </div>
                <p className="text-sm text-muted-foreground">{rule.description}</p>
                <p className="text-sm">{summary(rule)}</p>
                {rule.body ? <p className="line-clamp-2 text-sm whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere]">{rule.body}</p> : null}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
      <RuleEditor
        rule={editing}
        jobs={jobs}
        variableHelp={rules.variable_help}
        onClose={() => setEditing(null)}
        onSaved={(saved) => {
          setEditing(null);
          setRules((current) => ({ ...current, items: current.items.map((item) => (item.id === saved.id ? saved : item)) }));
        }}
      />
    </section>
  );
}
