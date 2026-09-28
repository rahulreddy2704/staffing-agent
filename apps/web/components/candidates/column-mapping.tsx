"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";
import type { CandidateImportDetail } from "@/lib/types";

const NAME_FIELDS = new Set(["full_name", "first_name", "last_name"]);

function mappingProblem(mapping: Record<string, string>, detail: CandidateImportDetail): string | null {
  const targets = Object.values(mapping).filter(Boolean);
  if (!targets.some((target) => NAME_FIELDS.has(target))) {
    return "Map a column to the candidate's name (full name, or first and last name).";
  }
  for (const field of detail.fields) {
    if (!field.multiple && targets.filter((target) => target === field.field).length > 1) {
      return `Only one column can be mapped to ${field.label}.`;
    }
  }
  return null;
}

/** Step 2 of a CSV import: match each column to a candidate field, then start the import. */
export function ColumnMappingForm({
  detail,
  onStarted,
}: {
  detail: CandidateImportDetail;
  onStarted: (detail: CandidateImportDetail) => void;
}) {
  const headers = detail.preview.headers ?? [];
  const samples = detail.preview.sample_rows ?? [];
  const [mapping, setMapping] = useState<Record<string, string>>(() =>
    Object.fromEntries(headers.map((header) => [header, detail.preview.suggested_mapping?.[header] ?? ""])),
  );
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const problem = mappingProblem(mapping, detail);
    setError(problem);
    if (problem) return;
    setPending(true);
    try {
      const body = { mapping: Object.fromEntries(Object.entries(mapping).map(([h, f]) => [h, f || null])) };
      onStarted(await api<CandidateImportDetail>(`/candidate-imports/${detail.id}/start`, { method: "POST", body }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't start the import. Please try again.");
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      <p className="text-sm text-muted-foreground">
        We guessed from the column names. Check each one; columns set to &ldquo;Don&apos;t import&rdquo; are ignored. Rows
        matching an existing candidate only fill in blank fields.
      </p>
      <Table aria-label="Column mapping">
        <TableHeader>
          <TableRow>
            <TableHead>Column in your file</TableHead>
            <TableHead>Sample values</TableHead>
            <TableHead>Import as</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {headers.map((header, index) => {
            const values = samples
              .map((row) => row[index])
              .filter(Boolean)
              .slice(0, 3);
            const selectId = `map-${index}`;
            return (
              <TableRow key={header}>
                <TableCell className="font-medium">
                  <label htmlFor={selectId}>{header}</label>
                </TableCell>
                <TableCell className="max-w-64 truncate text-muted-foreground" title={values.join(", ")}>
                  {values.length ? values.join(", ") : "(empty)"}
                </TableCell>
                <TableCell>
                  <NativeSelect
                    id={selectId}
                    size="sm"
                    value={mapping[header] ?? ""}
                    onChange={(event) => setMapping((current) => ({ ...current, [header]: event.target.value }))}
                    className="w-52"
                  >
                    <NativeSelectOption value="">Don&apos;t import</NativeSelectOption>
                    {detail.fields.map((field) => (
                      <NativeSelectOption key={field.field} value={field.field}>
                        {field.label}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <FormAlert message={error} />
      <SubmitButton pending={pending} pendingLabel="Starting…">
        Import {detail.total.toLocaleString("en-US")} {detail.total === 1 ? "row" : "rows"}
      </SubmitButton>
    </form>
  );
}
