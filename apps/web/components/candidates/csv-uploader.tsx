"use client";

import { FileSpreadsheet } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, apiUpload } from "@/lib/api";
import type { CandidateImportDetail } from "@/lib/types";

const MAX_BYTES = 5 * 1024 * 1024;

/** Step 1 of a CSV import: upload the file. Column mapping happens on the import's page. */
export function CsvUploader() {
  const router = useRouter();
  const inputId = useId();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("file");
    if (!(file instanceof File) || file.size === 0) {
      setError("Choose a CSV file.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setError("The CSV file is larger than 5 MB. Split it into smaller files.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const created = await apiUpload<CandidateImportDetail>("/candidate-imports/csv", form);
      router.push(`/candidates/imports/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The upload failed. Please try again.");
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      <div className="flex items-start gap-3 rounded-xl border border-dashed p-5">
        <FileSpreadsheet className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
        <div className="min-w-0 space-y-3">
          <div className="space-y-1">
            <Label htmlFor={inputId}>CSV export from your ATS</Label>
            <p className="text-sm text-muted-foreground">
              Any ATS export works (Bullhorn, Ceipal, JobDiva, spreadsheets). Next you&apos;ll match its columns to
              candidate fields. Up to 10,000 rows and 5 MB.
            </p>
          </div>
          <Input id={inputId} name="file" type="file" accept=".csv,text/csv" disabled={pending} className="max-w-sm" />
        </div>
      </div>
      <FormAlert message={error} />
      <SubmitButton pending={pending} pendingLabel="Reading the file…">
        Continue to column mapping
      </SubmitButton>
    </form>
  );
}
