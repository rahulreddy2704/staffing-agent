"use client";

import { CircleCheck, Download, ExternalLink, LoaderCircle } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PreparePanel } from "@/components/preparation/prepare-panel";
import { EmailVendorForm } from "@/components/submissions/email-vendor-form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { firstName } from "@/lib/format";
import { downloadResume, type ApplyDetails, type ApplyResult, type Submission } from "@/lib/submissions";
import type { RateUnit } from "@/lib/types";

export interface ApplyCandidate {
  id: string;
  full_name: string;
}

/** What the requirement already says, used to fill in the form. */
export interface ApplyDefaults {
  end_client: string | null;
  vendor_contact_email: string | null;
  rate_submitted?: string | null;
  rate_unit?: RateUnit | null;
  rtr_confirmed?: boolean;
}

type Step = "prepare" | "details" | "apply" | "done";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

/**
 * Apply one consultant to a requirement. Step 1 is BS4's prepare panel: the checklist, consent
 * (RTR) and the tailored resume. Step 2 (BS5) prepares the submission, then opens the posting
 * and downloads the resume, or emails the vendor from the recruiter's mailbox. Nothing is sent
 * to a site from here: the recruiter applies there and confirms with "Applied? Yes".
 */
export function ApplySheet({
  jobId,
  candidate,
  defaults,
  onClose,
  onChanged,
}: {
  jobId: string;
  candidate: ApplyCandidate | null;
  defaults: ApplyDefaults;
  onClose: () => void;
  onChanged: () => void;
}) {
  return (
    <Sheet open={candidate !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-3xl">
        {candidate ? <ApplyFlow key={candidate.id} jobId={jobId} candidate={candidate} defaults={defaults} onChanged={onChanged} onClose={onClose} /> : null}
      </SheetContent>
    </Sheet>
  );
}

function ApplyFlow({
  jobId,
  candidate,
  defaults,
  onChanged,
  onClose,
}: {
  jobId: string;
  candidate: ApplyCandidate;
  defaults: ApplyDefaults;
  onChanged: () => void;
  onClose: () => void;
}) {
  const [step, setStep] = useState<Step>("prepare");
  const [result, setResult] = useState<ApplyResult | null>(null);
  const [applied, setApplied] = useState<Submission | null>(null);
  const [opened, setOpened] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [endClient, setEndClient] = useState(defaults.end_client ?? "");
  const [vendorEmail, setVendorEmail] = useState(defaults.vendor_contact_email ?? "");
  const [rate, setRate] = useState(defaults.rate_submitted ? String(Number(defaults.rate_submitted)) : "");
  const [rateUnit, setRateUnit] = useState<RateUnit>(defaults.rate_unit ?? "hour");
  const [rtr, setRtr] = useState(defaults.rtr_confirmed ?? false);
  const name = firstName(candidate.full_name);

  async function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const body: ApplyDetails = {
      end_client: endClient.trim() || null,
      vendor_contact_email: vendorEmail.trim() || null,
      rate_submitted: rate ? Number(rate) : null,
      rate_unit: rate ? rateUnit : null,
      rtr_confirmed: rtr,
    };
    try {
      const next = await api<ApplyResult>(`/jobs/${encodeURIComponent(jobId)}/candidates/${encodeURIComponent(candidate.id)}/apply`, { method: "POST", body });
      setResult(next);
      setStep("apply");
      onChanged();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!result) return;
    setBusy(true);
    setError(null);
    try {
      setApplied(await api<Submission>(`/submissions/${encodeURIComponent(result.submission.id)}/applied`, { method: "POST", body: {} }));
      setStep("done");
      onChanged();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  function openPosting() {
    if (!result?.target.url) return;
    window.open(result.target.url, "_blank", "noopener,noreferrer");
    if (result.resume) downloadResume(result.resume.download_url);
    setOpened(true);
  }

  if (step === "done") {
    return (
      <>
        <SheetHeader>
          <SheetTitle>Applied</SheetTitle>
          <SheetDescription>{candidate.full_name} is in Submissions as applied. The vendor&apos;s reply moves it on.</SheetDescription>
        </SheetHeader>
        <div className="flex items-center gap-2 px-4 text-sm" role="status">
          <CircleCheck className="size-5 text-green-600" aria-hidden="true" />
          {applied?.end_client ? `Submitted for ${applied.end_client}.` : "Submitted."}
        </div>
        <SheetFooter>
          <Button onClick={onClose}>Close</Button>
        </SheetFooter>
      </>
    );
  }

  if (step === "prepare") {
    return (
      <div className="flex flex-col gap-4">
        <SheetHeader>
          <SheetTitle>Apply {candidate.full_name}</SheetTitle>
          <SheetDescription>Step 1 of 2: check {name} against this requirement and prepare the resume.</SheetDescription>
        </SheetHeader>
        <PreparePanel
          jobId={jobId}
          candidateId={candidate.id}
          onContinue={(prep) => {
            // The consent recorded in the checklist is the one the submission carries.
            if (prep.rtr) setRtr(true);
            setStep("details");
          }}
        />
      </div>
    );
  }

  if (step === "details" || !result) {
    return (
      <form onSubmit={prepare} className="flex flex-col gap-4" aria-label="Apply details">
        <SheetHeader>
          <SheetTitle>Apply {candidate.full_name}</SheetTitle>
          <SheetDescription>Step 2 of 2: confirm the details. Applying twice to the same end client is blocked, whichever vendor posted the role.</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4">
          <div className="space-y-1.5">
            <Label htmlFor="apply-end-client">End client</Label>
            <Input id="apply-end-client" value={endClient} onChange={(event) => setEndClient(event.target.value)} maxLength={200} placeholder="As the vendor named it" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="apply-vendor-email">Vendor contact email</Label>
            <Input id="apply-vendor-email" type="email" value={vendorEmail} onChange={(event) => setVendorEmail(event.target.value)} maxLength={320} />
          </div>
          <div className="grid grid-cols-[1fr_auto] items-end gap-2">
            <div className="space-y-1.5">
              <Label htmlFor="apply-rate">Rate submitted</Label>
              <Input id="apply-rate" type="number" inputMode="decimal" min={0} step="0.01" value={rate} onChange={(event) => setRate(event.target.value)} />
            </div>
            <NativeSelect aria-label="Rate unit" value={rateUnit} onChange={(event) => setRateUnit(event.target.value as RateUnit)}>
              <NativeSelectOption value="hour">per hour</NativeSelectOption>
              <NativeSelectOption value="year">per year</NativeSelectOption>
            </NativeSelect>
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 size-4" checked={rtr} onChange={(event) => setRtr(event.target.checked)} />
            <span>{name} agreed to be represented for this role (right to represent).</span>
          </label>
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
        </div>
        <SheetFooter>
          <Button type="submit" disabled={busy}>
            {busy ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
            Prepare application
          </Button>
          <Button type="button" variant="ghost" onClick={() => setStep("prepare")}>
            Back to the checks
          </Button>
        </SheetFooter>
      </form>
    );
  }

  const { target, resume } = result;
  return (
    <div className="flex flex-col gap-4">
      <SheetHeader>
        <SheetTitle>Apply {candidate.full_name}</SheetTitle>
        <SheetDescription>
          {target.method === "email" ? "Email the vendor from your mailbox." : target.url ? `Apply on ${target.site}, then come back and confirm.` : "Apply however the vendor asked, then confirm here."}
        </SheetDescription>
      </SheetHeader>
      <div className="space-y-4 px-4">
        {result.readiness ? (
          <p className="text-sm">
            Checks: <Badge variant="secondary">{result.readiness.status === "overridden" ? "Passed with an override" : "Passed"}</Badge>
          </p>
        ) : null}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-muted/40 p-3 text-sm">
          <span>
            {resume ? (resume.kind === "tailored" ? "Tailored resume (approved)" : `${resume.filename ?? "Resume"} (${name}'s own resume)`) : "No resume on file"}
          </span>
          {resume ? (
            <Button size="sm" variant="outline" onClick={() => downloadResume(resume.download_url)}>
              <Download aria-hidden="true" />
              Download
            </Button>
          ) : null}
        </div>

        {target.method === "email" ? (
          <EmailVendorForm
            result={result}
            onSent={(submission) => {
              setApplied(submission);
              setStep("done");
              onChanged();
            }}
          />
        ) : target.url ? (
          <Button onClick={openPosting}>
            {target.label}
            <ExternalLink aria-hidden="true" />
          </Button>
        ) : null}

        {target.method !== "email" || !result.email_draft?.from_email ? (
          <div className="space-y-2 border-t pt-4" role="group" aria-label="Applied?">
            <p className="text-sm font-medium">{opened || !target.url ? `Applied ${name}?` : "After you apply on the site:"}</p>
            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}
            <div className="flex gap-2">
              <Button variant={opened || !target.url ? "default" : "outline"} onClick={confirm} disabled={busy}>
                Yes, applied
              </Button>
              <Button variant="ghost" onClick={onClose}>
                Not yet
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
