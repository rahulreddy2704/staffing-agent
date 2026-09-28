import { FileSpreadsheet, FileText } from "lucide-react";
import Link from "next/link";

import { ImportStatusBadge } from "@/components/candidates/badges";
import { RetryButton } from "@/components/candidates/retry-button";
import { RelativeTime } from "@/components/relative-time";
import type { CandidateImport, Resume } from "@/lib/types";

export function importSummary(item: CandidateImport): string {
  if (item.status === "pending_mapping") return `${item.total.toLocaleString("en-US")} rows, waiting for column mapping`;
  const parts = [`${item.created} new`, `${item.merged} merged`];
  if (item.skipped) parts.push(`${item.skipped} unchanged`);
  if (item.duplicate) parts.push(`${item.duplicate} already on file`);
  if (item.failed) parts.push(`${item.failed} failed`);
  if (item.queued) parts.push(`${item.queued} parsing`);
  return parts.join(" · ");
}

export function RecentImports({ items }: { items: CandidateImport[] }) {
  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground">Nothing imported yet.</p>;
  }
  const now = Date.now();
  return (
    <ul className="divide-y">
      {items.map((item) => {
        const Icon = item.kind === "csv" ? FileSpreadsheet : FileText;
        const title = item.kind === "csv" ? (item.filename ?? "CSV import") : `${item.total} ${item.total === 1 ? "resume" : "resumes"}`;
        return (
          <li key={item.id} className="flex items-center gap-3 py-3 first:pt-0 last:pb-0">
            <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <Link
                href={`/candidates/imports/${item.id}`}
                className="block truncate text-sm font-medium underline-offset-4 hover:underline"
              >
                {title}
              </Link>
              <p className="text-xs text-muted-foreground">
                {importSummary(item)} · {item.created_by?.name ?? "Someone"},{" "}
                <RelativeTime value={item.created_at} now={now} />
              </p>
            </div>
            <ImportStatusBadge status={item.status} />
          </li>
        );
      })}
    </ul>
  );
}

export function FailedResumes({ items }: { items: Resume[] }) {
  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground">No failed parses. Every resume was read successfully.</p>;
  }
  return (
    <ul className="divide-y">
      {items.map((resume) => (
        <li key={resume.id} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
          <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{resume.filename}</p>
            <p className="text-xs text-destructive">{resume.error_message ?? "Parsing failed."}</p>
          </div>
          {resume.can_retry ? <RetryButton resume={resume} /> : null}
        </li>
      ))}
    </ul>
  );
}
