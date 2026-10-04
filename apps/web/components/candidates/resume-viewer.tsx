"use client";

import { Download, Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useState } from "react";

import { ResumeStatusBadge } from "@/components/candidates/badges";
import { RetryButton } from "@/components/candidates/retry-button";
import { DateTime } from "@/components/date-time";
import { FormAlert } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api, apiUpload } from "@/lib/api";
import { API_PREFIX } from "@/lib/constants";
import { formatFileSize } from "@/lib/candidates";
import type { Resume, ResumeDetail } from "@/lib/types";

const PDF = "application/pdf";

function versionLabel(resume: Resume): string {
  const version = resume.version ? `Version ${resume.version}` : "Unversioned";
  return `${version} · ${resume.filename}`;
}

/** The original file (PDFs inline, Word as extracted text), resume versions, and new uploads. */
export function ResumeViewer({ candidateId, resumes }: { candidateId: string; resumes: Resume[] }) {
  const router = useRouter();
  const inputId = useId();
  const [selectedId, setSelectedId] = useState(resumes[0]?.id ?? "");
  const [text, setText] = useState<{ id: string; value: string | null } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selected = resumes.find((resume) => resume.id === selectedId) ?? resumes[0];
  const isPdf = selected?.content_type === PDF;

  useEffect(() => {
    if (!selected || isPdf || text?.id === selected.id) return;
    let cancelled = false;
    api<ResumeDetail>(`/resumes/${encodeURIComponent(selected.id)}`)
      .then((detail) => {
        if (!cancelled) setText({ id: detail.id, value: detail.raw_text });
      })
      .catch(() => {
        if (!cancelled) setText({ id: selected.id, value: null });
      });
    return () => {
      cancelled = true;
    };
  }, [selected, isPdf, text?.id]);

  async function uploadVersion(file: File | undefined) {
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const resume = await apiUpload<Resume>(`/candidates/${encodeURIComponent(candidateId)}/resumes`, form);
      setSelectedId(resume.id);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The upload failed. Please try again.");
    } finally {
      setUploading(false);
    }
  }

  const fileUrl = selected ? `${API_PREFIX}/resumes/${encodeURIComponent(selected.id)}/file` : "";

  return (
    <section aria-labelledby="resume-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="resume-title">Resume</h2>
          </CardTitle>
          <CardAction>
            <Button asChild variant="outline" size="sm" aria-disabled={uploading}>
              <label htmlFor={inputId} className="cursor-pointer">
                <Upload aria-hidden="true" />
                {uploading ? "Uploading…" : "Upload newer resume"}
              </label>
            </Button>
            <input
              id={inputId}
              type="file"
              accept=".pdf,.docx"
              className="sr-only"
              disabled={uploading}
              onChange={(event) => {
                void uploadVersion(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
          </CardAction>
        </CardHeader>
        <CardContent className="gap-4">
          <FormAlert message={error} />
          {!selected ? (
            <p className="text-sm text-muted-foreground">No resume on file. Upload one to fill in experience and education.</p>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                {resumes.length > 1 ? (
                  <NativeSelect
                    aria-label="Resume version"
                    size="sm"
                    value={selected.id}
                    onChange={(event) => setSelectedId(event.target.value)}
                    className="max-w-full"
                  >
                    {resumes.map((resume) => (
                      <NativeSelectOption key={resume.id} value={resume.id}>
                        {versionLabel(resume)}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                ) : (
                  <p className="text-sm font-medium [overflow-wrap:anywhere]">{selected.filename}</p>
                )}
                <ResumeStatusBadge status={selected.status} />
                <span className="text-xs text-muted-foreground">
                  {formatFileSize(selected.file_size)} · uploaded <DateTime value={selected.created_at} />
                </span>
                <Button asChild variant="ghost" size="xs">
                  <a href={fileUrl} download={selected.filename}>
                    <Download aria-hidden="true" />
                    Download
                  </a>
                </Button>
              </div>
              {selected.status === "failed" ? (
                <div className="flex items-start justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-3">
                  <p className="text-sm text-destructive">{selected.error_message ?? "Parsing failed."}</p>
                  {selected.can_retry ? <RetryButton resume={selected} /> : null}
                </div>
              ) : null}
              {isPdf ? (
                <iframe
                  key={selected.id}
                  src={fileUrl}
                  title={`Resume: ${selected.filename}`}
                  className="h-[70vh] min-h-96 w-full rounded-lg border"
                />
              ) : text?.id === selected.id ? (
                text.value ? (
                  <pre className="max-h-[70vh] overflow-auto rounded-lg border bg-muted/30 p-4 font-sans text-sm whitespace-pre-wrap">
                    {text.value}
                  </pre>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    The text of this Word file appears once it&apos;s parsed. Download it to view the original.
                  </p>
                )
              ) : (
                <p className="text-sm text-muted-foreground">Loading…</p>
              )}
            </>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
