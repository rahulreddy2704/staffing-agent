"use client";

import { UserPlus } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { RelativeTime } from "@/components/relative-time";
import { ApplySheet, type ApplyCandidate, type ApplyDefaults } from "@/components/submissions/apply-sheet";
import { ConsultantPicker } from "@/components/submissions/consultant-picker";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { TrustTrail } from "@/components/submissions/trust-trail";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { APPLIED_VIA_LABELS, SUBMISSION_STATUS_LABELS, submissionRate, type Submission } from "@/lib/submissions";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

function detail(submission: Submission): string {
  const parts = [submissionRate(submission), submission.end_client ? `for ${submission.end_client}` : null];
  if (submission.status === "ready") {
    if (submission.email?.status === "queued") parts.unshift("Email sending…");
    else if (submission.email?.status === "failed") parts.unshift("Email failed");
    else parts.unshift("Not sent yet");
  } else if (submission.applied_via) {
    parts.unshift(`Applied ${APPLIED_VIA_LABELS[submission.applied_via]}${submission.applied_by ? ` by ${submission.applied_by.name}` : ""}`);
  }
  return parts.filter(Boolean).join(" · ");
}

function loadError(err: unknown): string {
  return err instanceof ApiError ? err.message : "Couldn't load the submissions.";
}

/** The consultants applied (or being applied) to one requirement, and the way to apply more.
 * `refreshKey` reloads the list; `onChanged` tells the page an application changed. */
export function RequirementSubmissions({
  jobId,
  canApply,
  defaults,
  refreshKey = 0,
  onChanged,
}: {
  jobId: string;
  canApply: boolean;
  defaults: ApplyDefaults;
  refreshKey?: number;
  onChanged?: () => void;
}) {
  const [items, setItems] = useState<Submission[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [applying, setApplying] = useState<{ candidate: ApplyCandidate; defaults: ApplyDefaults } | null>(null);
  const [withdrawing, setWithdrawing] = useState<Submission | null>(null);

  const fetchList = useCallback(() => api<{ items: Submission[] }>(`/jobs/${encodeURIComponent(jobId)}/submissions`), [jobId]);
  const load = useCallback(async () => {
    try {
      setItems((await fetchList()).items);
      setError(null);
    } catch (err) {
      setError(loadError(err));
    }
  }, [fetchList]);

  useEffect(() => {
    // Ignore a response for a requirement the page has already left.
    let current = true;
    fetchList()
      .then((list) => current && setItems(list.items))
      .catch((err) => current && setError(loadError(err)));
    return () => {
      current = false;
    };
  }, [fetchList, refreshKey]);

  const live = (items ?? []).filter((item) => item.status !== "withdrawn");
  return (
    <Card>
      <CardHeader>
        <CardTitle>Submissions</CardTitle>
        {canApply ? (
          <CardAction>
            <Button size="sm" variant="outline" onClick={() => setPicking(true)}>
              <UserPlus aria-hidden="true" />
              Apply a consultant
            </Button>
          </CardAction>
        ) : null}
      </CardHeader>
      <CardContent>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        {items === null ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : live.length === 0 ? (
          <p className="text-sm text-muted-foreground">No one applied yet.</p>
        ) : (
          <ul className="divide-y" aria-label="Submissions">
            {live.map((submission) => (
              <li key={submission.id} className="space-y-1.5 py-2.5 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <Link href={`/candidates/${submission.candidate.id}`} className="truncate font-medium underline-offset-4 hover:underline">
                    {submission.candidate.full_name}
                  </Link>
                  <Badge variant={submission.status === "ready" ? "outline" : "secondary"}>{SUBMISSION_STATUS_LABELS[submission.status]}</Badge>
                </div>
                <p className="text-muted-foreground">
                  {detail(submission)}
                  {submission.applied_at ? (
                    <>
                      {" · "}
                      <RelativeTime value={submission.applied_at} />
                    </>
                  ) : null}
                </p>
                {submission.status === "ready" ? (
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        setApplying({
                          candidate: submission.candidate,
                          defaults: {
                            end_client: submission.end_client,
                            vendor_contact_email: submission.vendor_contact_email,
                            rate_submitted: submission.rate_submitted,
                            rate_unit: submission.rate_unit,
                            rtr_confirmed: submission.rtr_confirmed_at !== null,
                          },
                        })
                      }
                    >
                      Continue
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setWithdrawing(submission)}>
                      Withdraw
                    </Button>
                  </div>
                ) : null}
                <TrustTrail submissionId={submission.id} />
              </li>
            ))}
          </ul>
        )}
      </CardContent>
      <ConsultantPicker
        open={picking}
        onClose={() => setPicking(false)}
        onPick={(candidate) => {
          setPicking(false);
          setApplying({ candidate, defaults });
        }}
      />
      <ApplySheet
        jobId={jobId}
        candidate={applying?.candidate ?? null}
        defaults={applying?.defaults ?? defaults}
        onClose={() => setApplying(null)}
        onChanged={() => {
          void load();
          onChanged?.();
        }}
      />
      <WithdrawSheet
        submission={withdrawing}
        onClose={() => setWithdrawing(null)}
        onDone={() => {
          setWithdrawing(null);
          void load();
        }}
      />
    </Card>
  );
}

function WithdrawSheet({ submission, onClose, onDone }: { submission: Submission | null; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!submission) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/submissions/${encodeURIComponent(submission.id)}/withdraw`, { method: "POST", body: { reason: reason.trim() } });
      setReason("");
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={submission !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent>
        <form onSubmit={submit} className="flex h-full flex-col" aria-label="Withdraw submission">
          <SheetHeader>
            <SheetTitle>Withdraw {submission?.candidate.full_name}</SheetTitle>
            <SheetDescription>Nothing was sent yet, so another vendor can still get this consultant for the same end client.</SheetDescription>
          </SheetHeader>
          <div className="space-y-2 px-4">
            <Label htmlFor="withdraw-reason">Reason</Label>
            <textarea id="withdraw-reason" value={reason} onChange={(event) => setReason(event.target.value)} rows={3} maxLength={500} required className={TEXTAREA} />
            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}
          </div>
          <SheetFooter>
            <Button type="submit" variant="destructive" disabled={busy || !reason.trim()}>
              Withdraw
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  );
}
