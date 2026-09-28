"use client";

import { LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ImportStatusBadge, ResumeStatusBadge } from "@/components/candidates/badges";
import { ColumnMappingForm } from "@/components/candidates/column-mapping";
import { importSummary } from "@/components/candidates/import-lists";
import { RetryButton } from "@/components/candidates/retry-button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { MATCH_REASON_LABELS, formatFileSize } from "@/lib/candidates";
import type { CandidateImportDetail, Resume } from "@/lib/types";

const POLL_MS = 2000;

function isWorking(detail: CandidateImportDetail): boolean {
  return detail.status === "queued" || detail.status === "processing" || detail.queued > 0;
}

function Counter({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border px-4 py-3">
      <p className="text-2xl font-semibold tabular-nums">{value.toLocaleString("en-US")}</p>
      <p className="text-xs text-muted-foreground">{label}</p>
    </div>
  );
}

function resumeOutcome(resume: Resume): string {
  if (resume.status === "parsed") {
    return resume.match_reason ? `Merged into an existing candidate (${MATCH_REASON_LABELS[resume.match_reason]})` : "New candidate";
  }
  if (resume.status === "duplicate") return "This exact file is already on the candidate";
  if (resume.status === "failed") return resume.error_message ?? "Parsing failed";
  return "Parsing…";
}

/** A resume batch or CSV import: column mapping, live progress, then the outcome per file or row. */
export function ImportView({ initial }: { initial: CandidateImportDetail }) {
  const [detail, setDetail] = useState(initial);
  const working = isWorking(detail);

  useEffect(() => {
    if (!working) return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const next = await api<CandidateImportDetail>(`/candidate-imports/${encodeURIComponent(detail.id)}`);
        if (!cancelled) setDetail(next);
      } catch {
        // Keep showing the last state; the next tick tries again.
      }
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [working, detail.id]);

  function onRetried(resume: Resume) {
    setDetail((current) => ({
      ...current,
      status: "processing",
      queued: current.queued + 1,
      failed: Math.max(0, current.failed - 1),
      resumes: current.resumes.map((item) => (item.id === resume.id ? resume : item)),
    }));
  }

  if (detail.kind === "csv" && detail.status === "pending_mapping") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>
            <h2>Match columns to candidate fields</h2>
          </CardTitle>
          <CardDescription>
            {detail.filename} · {detail.total.toLocaleString("en-US")} rows
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ColumnMappingForm detail={detail} onStarted={setDetail} />
        </CardContent>
      </Card>
    );
  }

  const done = detail.created + detail.merged + detail.skipped + detail.failed + detail.duplicate;
  const percent = detail.total ? Math.round((Math.min(done, detail.total) / detail.total) * 100) : 0;

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <h2>{working ? "Importing…" : detail.status === "failed" ? "Import failed" : "Import finished"}</h2>
            <ImportStatusBadge status={detail.status} />
          </CardTitle>
          <CardDescription aria-live="polite">{detail.error_message ?? importSummary(detail)}</CardDescription>
        </CardHeader>
        <CardContent className="gap-4">
          {working ? (
            <div className="space-y-1.5">
              <div
                role="progressbar"
                aria-label="Import progress"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={percent}
                className="h-2 overflow-hidden rounded-full bg-muted"
              >
                <div className="h-full bg-primary transition-all" style={{ width: `${percent}%` }} />
              </div>
              <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <LoaderCircle className="size-3 animate-spin" aria-hidden="true" />
                {done} of {detail.total} processed. You can leave this page; the import keeps running.
              </p>
            </div>
          ) : null}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Counter label="New candidates" value={detail.created} />
            <Counter label="Merged into existing" value={detail.merged} />
            <Counter label={detail.kind === "csv" ? "Unchanged" : "Already on file"} value={detail.kind === "csv" ? detail.skipped : detail.duplicate} />
            <Counter label="Failed" value={detail.failed} />
          </div>
          {!working ? (
            // A full page load, not a client navigation: the list is surely fresh after an
            // import, and Next.js 15.5 sometimes drops a <Link> click here (vercel/next.js#98305).
            // eslint-disable-next-line @next/next/no-html-link-for-pages
            <a href="/candidates" className="text-sm font-medium underline underline-offset-4">
              View candidates
            </a>
          ) : null}
        </CardContent>
      </Card>

      {detail.kind === "resumes" && detail.resumes.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>
              <h2>Files</h2>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <Table aria-label="Uploaded files">
              <TableHeader>
                <TableRow>
                  <TableHead>File</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {detail.resumes.map((resume) => (
                  <TableRow key={resume.id}>
                    <TableCell className="max-w-56">
                      <p className="truncate font-medium">{resume.filename}</p>
                      <p className="text-xs text-muted-foreground">{formatFileSize(resume.file_size)}</p>
                    </TableCell>
                    <TableCell>
                      <ResumeStatusBadge status={resume.status} />
                    </TableCell>
                    <TableCell className={resume.status === "failed" ? "whitespace-normal text-destructive" : "whitespace-normal text-muted-foreground"}>
                      {resumeOutcome(resume)}
                    </TableCell>
                    <TableCell className="text-right">
                      {resume.can_retry ? (
                        <RetryButton resume={resume} onRetried={onRetried} />
                      ) : resume.candidate_id ? (
                        <Link href={`/candidates/${resume.candidate_id}`} prefetch={false} className="text-sm underline underline-offset-4">
                          Open
                        </Link>
                      ) : null}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      ) : null}

      {detail.kind === "csv" && detail.row_errors.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>
              <h2>Rows not imported</h2>
            </CardTitle>
            <CardDescription>Fix these rows in your file and import it again; imported rows won&apos;t be duplicated.</CardDescription>
          </CardHeader>
          <CardContent>
            <Table aria-label="Rows not imported">
              <TableHeader>
                <TableRow>
                  <TableHead className="w-20">Row</TableHead>
                  <TableHead>Problem</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {detail.row_errors.map((item) => (
                  <TableRow key={item.row}>
                    <TableCell className="tabular-nums">{item.row}</TableCell>
                    <TableCell className="whitespace-normal">{item.message}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
