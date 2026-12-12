"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";

import { RelativeTime } from "@/components/relative-time";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { APPLIED_VIA_LABELS } from "@/lib/submissions";

export type TrustEvent = {
  action: string;
  occurred_at: string;
  actor: string;
  detail: Record<string, unknown>;
};

export type Trust = {
  submission_id: string;
  sent: boolean;
  sent_at: string | null;
  sent_by: string | null;
  via: keyof typeof APPLIED_VIA_LABELS | null;
  source: string | null;
  verification: string | null;
  duplicate_check: string | null;
  events: TrustEvent[];
};

const VERIFICATION_LABELS: Record<string, string> = {
  passed: "Passed",
  overridden: "Failed, then overridden by a person",
  failed: "Failed",
  not_verified: "Not verified",
};

const ACTION_LABELS: Record<string, string> = {
  "submission.created": "Prepared",
  "submission.updated": "Updated",
  "submission.email_queued": "Email queued",
  "submission.email_sent": "Email sent",
  "submission.email_failed": "Email failed",
  "submission.applied": "Marked as applied",
  "submission.status_changed": "Status changed",
  "submission.followed_up": "Vendor followed up",
  "submission.withdrawn": "Withdrawn",
};

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap gap-x-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}

function notRecorded(value: string | null, labels?: Record<string, string>): string {
  if (value === null) return "Not recorded (sent before this was logged)";
  return labels?.[value] ?? value;
}

/** What the send recorded: source, checks, duplicate check and who clicked send. Read from the
 * audit log on demand, so the requirement list stays light. */
export function TrustTrail({ submissionId }: { submissionId: string }) {
  const [open, setOpen] = useState(false);
  const [trust, setTrust] = useState<Trust | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (!next || trust !== null) return;
    try {
      setTrust(await api<Trust>(`/submissions/${encodeURIComponent(submissionId)}/trust`));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load the trust trail.");
    }
  }

  return (
    <div>
      <Button size="sm" variant="ghost" aria-expanded={open} onClick={toggle}>
        {open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
        Trust trail
      </Button>
      {open ? (
        <div className="mt-1.5 space-y-2 rounded-md border bg-muted/40 p-3 text-sm">
          {error ? (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          ) : trust === null ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : (
            <>
              <dl className="grid gap-1">
                <Fact label="Sent by">
                  {trust.sent ? (
                    <>
                      {trust.sent_by ?? "Not recorded"}
                      {trust.via ? ` · ${APPLIED_VIA_LABELS[trust.via]}` : ""}
                      {trust.sent_at ? (
                        <>
                          {" · "}
                          <RelativeTime value={trust.sent_at} />
                        </>
                      ) : null}
                    </>
                  ) : (
                    "Not sent yet"
                  )}
                </Fact>
                <Fact label="Source">{trust.source ?? "Not recorded (sent before this was logged)"}</Fact>
                <Fact label="Verification">{trust.sent ? notRecorded(trust.verification, VERIFICATION_LABELS) : "Not sent yet"}</Fact>
                <Fact label="Duplicate check">
                  {trust.sent ? (trust.duplicate_check === "clear" ? "Clear: not sent to this end client before" : notRecorded(trust.duplicate_check)) : "Not sent yet"}
                </Fact>
              </dl>
              <ol className="space-y-0.5 border-t pt-2" aria-label="Activity">
                {trust.events.map((event) => (
                  <li key={`${event.occurred_at}-${event.action}`} className="text-muted-foreground">
                    <RelativeTime value={event.occurred_at} />
                    {" · "}
                    {ACTION_LABELS[event.action] ?? event.action}
                    {" by "}
                    {event.actor}
                  </li>
                ))}
              </ol>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
