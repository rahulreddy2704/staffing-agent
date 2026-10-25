"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { ANSWER_LABELS, type Answer, type Confirmation, type ItemKey } from "@/lib/confirmations";

export interface ConfirmTarget {
  id: string;
  full_name: string;
}

interface ConfirmationSheetProps {
  jobId: string;
  target: ConfirmTarget | null;
  onClose: () => void;
}

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

/**
 * The recruiter's checklist for one consultant on a requirement. Answers come from the vendor's
 * reply or from the consultant's link. The app sends nothing: the recruiter copies the link into
 * their own text or email, then marks it sent.
 */
export function ConfirmationSheet({ jobId, target, onClose }: ConfirmationSheetProps) {
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!target) return;
    let cancelled = false;
    api<Confirmation>(`/requirements/${encodeURIComponent(jobId)}/confirmations`, {
      method: "POST",
      body: { candidate_id: target.id },
    })
      .then((data) => {
        if (cancelled) return;
        setConfirmation(data);
        setNotes(data.notes ?? "");
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(message(err));
      });
    return () => {
      cancelled = true;
    };
  }, [jobId, target]);

  async function save(body: Record<string, unknown>) {
    if (!confirmation) return;
    setBusy(true);
    setError(null);
    try {
      setConfirmation(await api<Confirmation>(`/confirmations/${encodeURIComponent(confirmation.id)}`, { method: "PATCH", body }));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function markSent() {
    if (!confirmation) return;
    setBusy(true);
    setError(null);
    try {
      setConfirmation(await api<Confirmation>(`/confirmations/${encodeURIComponent(confirmation.id)}/sent`, { method: "POST" }));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function copyLink() {
    if (!confirmation) return;
    try {
      await navigator.clipboard.writeText(confirmation.link_url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy. Select the link and copy it by hand.");
    }
  }

  const pending = confirmation?.items.filter((item) => item.answer === null || item.answer === "negotiating").length ?? 0;

  return (
    <Sheet open={target !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent className="overflow-y-auto sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Confirm with {target?.full_name ?? "the consultant"}</SheetTitle>
          <SheetDescription>Record each answer. Nothing is sent without your click.</SheetDescription>
        </SheetHeader>

        <div className="space-y-5 px-4 pb-6 text-sm">
          {error ? (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}

          {!confirmation ? (
            !error ? <p role="status">Opening the checklist…</p> : null
          ) : (
            <>
              <div className="space-y-2">
                <p className="font-medium">Consultant link</p>
                <p className="text-xs text-muted-foreground">
                  Send this link to the consultant by text or email from your own tools. They answer the four points on their phone.
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" variant="outline" onClick={copyLink}>
                    {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                    {copied ? "Copied" : "Copy link"}
                  </Button>
                  <Button type="button" variant="outline" onClick={markSent} disabled={busy}>
                    {confirmation.sent_at ? "Sent again" : "Mark link as sent"}
                  </Button>
                </div>
              </div>

              <ol className="space-y-4" aria-label="Checklist">
                {confirmation.items.map((item) => (
                  <li key={item.key} className="space-y-2 rounded-md border p-3">
                    <p className="font-medium">{item.label}</p>
                    <div role="group" aria-label={item.label} className="grid grid-cols-3 gap-2">
                      {(Object.keys(ANSWER_LABELS) as Answer[]).map((value) => (
                        <Button
                          key={value}
                          type="button"
                          size="sm"
                          variant={item.answer === value ? "default" : "outline"}
                          aria-pressed={item.answer === value}
                          disabled={busy}
                          onClick={() => void save({ [item.key as ItemKey]: value })}
                        >
                          {ANSWER_LABELS[value]}
                        </Button>
                      ))}
                    </div>
                  </li>
                ))}
              </ol>

              <div className="space-y-2">
                <label htmlFor="confirmation-notes" className="block font-medium">
                  Notes
                </label>
                <textarea
                  id="confirmation-notes"
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                  rows={3}
                  maxLength={1000}
                  value={notes}
                  onChange={(event) => setNotes(event.target.value)}
                  onBlur={() => {
                    if (notes !== (confirmation.notes ?? "")) void save({ notes: notes.trim() || null });
                  }}
                />
              </div>

              <div className="flex items-center gap-2">
                {confirmation.ready ? (
                  <Badge>Ready to submit</Badge>
                ) : (
                  <p className="text-muted-foreground">
                    {`${pending} ${pending === 1 ? "point is" : "points are"} open or negotiating. Ready to submit stays off until each is Yes or No.`}
                  </p>
                )}
              </div>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
