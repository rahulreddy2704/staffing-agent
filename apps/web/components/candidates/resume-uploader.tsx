"use client";

import { FileText, LoaderCircle, Upload, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useRef, useState, type DragEvent } from "react";

import { FormAlert } from "@/components/form";
import { Button } from "@/components/ui/button";
import { ApiError, apiUpload } from "@/lib/api";
import { formatFileSize } from "@/lib/candidates";
import type { ResumeUploadResult } from "@/lib/types";
import { cn } from "@/lib/utils";

const MAX_BYTES = 10 * 1024 * 1024;
const MAX_FILES = 200;
// Small requests: steady progress, and one slow file doesn't hold up the rest.
const FILES_PER_REQUEST = 5;
const ACCEPT = ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";

interface Rejection {
  filename: string;
  reason: string;
}

function localCheck(file: File): string | null {
  if (!/\.(pdf|docx)$/i.test(file.name)) {
    return /\.doc$/i.test(file.name) ? "Old Word (.doc) files aren't supported. Save it as .docx or PDF." : "Only PDF and Word (.docx) files are supported.";
  }
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_BYTES) return "The file is larger than 10 MB.";
  return null;
}

export function ResumeUploader() {
  const router = useRouter();
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [rejected, setRejected] = useState<Rejection[]>([]);
  const [dragging, setDragging] = useState(false);
  const [sent, setSent] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  function addFiles(list: FileList | null) {
    if (!list) return;
    const accepted: File[] = [];
    const refused: Rejection[] = [];
    for (const file of Array.from(list)) {
      const reason = localCheck(file);
      if (reason) refused.push({ filename: file.name, reason });
      else accepted.push(file);
    }
    setFiles((current) => {
      const known = new Set(current.map((f) => `${f.name}:${f.size}`));
      const merged = [...current, ...accepted.filter((f) => !known.has(`${f.name}:${f.size}`))];
      return merged.slice(0, MAX_FILES);
    });
    setRejected(refused);
    setError(null);
  }

  function onDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    addFiles(event.dataTransfer.files);
  }

  async function upload() {
    setError(null);
    setSent(0);
    let importId: string | null = null;
    const refused: Rejection[] = [];
    try {
      for (let start = 0; start < files.length; start += FILES_PER_REQUEST) {
        const form = new FormData();
        for (const file of files.slice(start, start + FILES_PER_REQUEST)) form.append("files", file);
        if (importId) form.append("import_id", importId);
        const result = await apiUpload<ResumeUploadResult>("/candidate-imports/resumes", form);
        importId = result.candidate_import?.id ?? importId;
        refused.push(...result.rejected);
        setSent(Math.min(start + FILES_PER_REQUEST, files.length));
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? `${err.message}${importId ? " Files sent before the error were kept." : ""}`
          : "The upload failed. Please try again.",
      );
      setSent(null);
      if (!importId) return;
    }
    if (importId) {
      router.push(`/candidates/imports/${importId}`);
      return;
    }
    setRejected(refused);
    setSent(null);
  }

  const uploading = sent !== null;

  return (
    <div className="space-y-4">
      <label
        htmlFor={inputId}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex cursor-pointer flex-col items-center gap-2 rounded-xl border border-dashed px-6 py-10 text-center transition-colors",
          "focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50 hover:bg-muted/40",
          dragging && "border-ring bg-muted/60",
        )}
      >
        <Upload className="size-6 text-muted-foreground" aria-hidden="true" />
        <span className="font-medium">Drop resumes here, or click to choose files</span>
        <span className="text-sm text-muted-foreground">PDF or Word (.docx), up to 10 MB each. Scanned images aren&apos;t supported yet.</span>
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          multiple
          accept={ACCEPT}
          className="sr-only"
          disabled={uploading}
          onChange={(event) => {
            addFiles(event.target.files);
            event.target.value = "";
          }}
        />
      </label>

      <FormAlert message={error} />

      {rejected.length > 0 ? (
        <div role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm">
          <p className="font-medium text-destructive">
            {rejected.length === 1 ? "1 file wasn't added" : `${rejected.length} files weren't added`}
          </p>
          <ul className="mt-1 space-y-0.5 text-muted-foreground">
            {rejected.map((item) => (
              <li key={item.filename} className="[overflow-wrap:anywhere]">
                <span className="font-medium text-foreground">{item.filename}</span>: {item.reason}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {files.length > 0 ? (
        <div className="space-y-3">
          <ul className="max-h-72 divide-y overflow-y-auto rounded-lg border" aria-label="Files to upload">
            {files.map((file) => (
              <li key={`${file.name}:${file.size}`} className="flex items-center gap-3 px-3 py-2 text-sm">
                <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate">{file.name}</span>
                <span className="shrink-0 text-muted-foreground">{formatFileSize(file.size)}</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  disabled={uploading}
                  aria-label={`Remove ${file.name}`}
                  onClick={() => setFiles((current) => current.filter((f) => f !== file))}
                >
                  <X aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
          <div className="flex items-center gap-3">
            <Button onClick={upload} disabled={uploading} aria-busy={uploading || undefined}>
              {uploading ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
              {uploading
                ? `Uploading ${sent} of ${files.length}…`
                : `Upload ${files.length} ${files.length === 1 ? "resume" : "resumes"}`}
            </Button>
            {!uploading ? (
              <Button variant="ghost" onClick={() => setFiles([])}>
                Clear
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
