"use client";

import { Check, X } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { FACT_SOURCE_LABELS, type Fact, type Writeup } from "@/lib/submittals";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

function FactLine({ label, fact }: { label: string; fact: Fact | null }) {
  return (
    <div className="flex flex-wrap gap-x-2">
      <dt className="font-medium">{label}</dt>
      <dd>
        {fact ? fact.text : <span className="text-muted-foreground">Not known: left out</span>}
        {fact ? <span className="text-xs text-muted-foreground"> ({FACT_SOURCE_LABELS[fact.source]})</span> : null}
      </dd>
    </div>
  );
}

/** The write-up as the client will read it, plus the pre-screen's red flags for the approver. */
export function WriteupView({ writeup }: { writeup: Writeup }) {
  const screening = writeup.screening;
  return (
    <div className="space-y-5">
      <section aria-labelledby="fit-heading" className="space-y-2">
        <h3 id="fit-heading" className="font-semibold">
          Why they fit
        </h3>
        {writeup.fit.length ? (
          <ul className="list-disc space-y-1 pl-5">
            {writeup.fit.map((line) => (
              <li key={line.text}>{line.text}</li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground">No fit lines. Add your own; each must come from the resume.</p>
        )}
      </section>
      {writeup.skills.length ? (
        <section aria-labelledby="skills-heading" className="space-y-2">
          <h3 id="skills-heading" className="font-semibold">
            Skills vs requirements
          </h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Requirement</TableHead>
                <TableHead>Shown</TableHead>
                <TableHead>Where</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {writeup.skills.map((row) => (
                <TableRow key={`${row.kind}-${row.skill}`}>
                  <TableCell>
                    {row.skill}
                    <span className="text-xs text-muted-foreground">{row.kind === "must" ? " (must-have)" : " (nice to have)"}</span>
                  </TableCell>
                  <TableCell>
                    {row.found ? (
                      <Check aria-label="Yes" className="size-4 text-emerald-700" />
                    ) : (
                      <X aria-label="No" className="size-4 text-muted-foreground" />
                    )}
                  </TableCell>
                  <TableCell className="whitespace-normal text-muted-foreground">{row.found ? row.evidence : "Not on the resume"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </section>
      ) : null}
      <dl className="space-y-1">
        <FactLine label="Rate" fact={writeup.rate} />
        <FactLine label="Availability" fact={writeup.availability} />
        <FactLine label="Work authorization" fact={writeup.work_auth} />
      </dl>
      {screening ? (
        <section aria-labelledby="screen-heading" className="space-y-2">
          <h3 id="screen-heading" className="font-semibold">
            Pre-screen{screening.score != null ? `: ${screening.score}/100` : null}
          </h3>
          <ul className="list-disc space-y-1 pl-5">
            {screening.highlights.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {screening.red_flags.length ? (
            <div className="rounded-md border border-amber-600/40 bg-amber-500/10 p-2" role="note">
              <p className="text-xs font-medium">Red flags (for you only, never sent to the client)</p>
              <ul className="list-disc pl-5">
                {screening.red_flags.map((flag) => (
                  <li key={flag}>{flag}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}

export interface WriteupEdits {
  fit: string[];
  rate: string;
  availability: string;
  work_auth: string;
}

/** Edit the fit lines (one per line; new wording must trace to the resume) and the facts. */
export function WriteupForm({
  writeup,
  busy,
  error,
  onSave,
  onCancel,
}: {
  writeup: Writeup;
  busy: boolean;
  error: string | null;
  onSave: (edits: WriteupEdits) => void;
  onCancel: () => void;
}) {
  const [fit, setFit] = useState(writeup.fit.map((line) => line.text).join("\n"));
  const [rate, setRate] = useState(writeup.rate?.text ?? "");
  const [availability, setAvailability] = useState(writeup.availability?.text ?? "");
  const [workAuth, setWorkAuth] = useState(writeup.work_auth?.text ?? "");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const lines = fit
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    onSave({
      fit: lines,
      rate: rate.trim(),
      availability: availability.trim(),
      work_auth: workAuth.trim(),
    });
  }

  return (
    <form onSubmit={submit} className="space-y-3" aria-label="Edit the write-up">
      <div className="space-y-1.5">
        <Label htmlFor="submittal-fit">Why they fit (one line each)</Label>
        <textarea id="submittal-fit" value={fit} onChange={(event) => setFit(event.target.value)} rows={6} className={TEXTAREA} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label htmlFor="submittal-rate">Rate</Label>
          <Input id="submittal-rate" value={rate} onChange={(event) => setRate(event.target.value)} maxLength={200} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="submittal-availability">Availability</Label>
          <Input id="submittal-availability" value={availability} onChange={(event) => setAvailability(event.target.value)} maxLength={200} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="submittal-work-auth">Work authorization</Label>
          <Input id="submittal-work-auth" value={workAuth} onChange={(event) => setWorkAuth(event.target.value)} maxLength={200} />
        </div>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={busy}>
          Save changes
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
