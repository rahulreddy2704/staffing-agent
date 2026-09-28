"use client";

import { RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import type { Resume } from "@/lib/types";

interface RetryButtonProps {
  resume: Pick<Resume, "id" | "filename">;
  /** Called with the re-queued resume. Without it, the page's server data is refreshed. */
  onRetried?: (resume: Resume) => void;
}

export function RetryButton({ resume, onRetried }: RetryButtonProps) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function retry() {
    setPending(true);
    setError(null);
    try {
      const queued = await api<Resume>(`/resumes/${encodeURIComponent(resume.id)}/retry`, { method: "POST" });
      if (onRetried) onRetried(queued);
      else router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't retry. Please try again.");
      if (err instanceof ApiError && err.status === 409) router.refresh();
    } finally {
      setPending(false);
    }
  }

  return (
    <span className="inline-flex flex-col items-end gap-1">
      <Button variant="outline" size="xs" onClick={retry} disabled={pending} aria-label={`Retry parsing ${resume.filename}`}>
        <RotateCw className={pending ? "animate-spin" : undefined} aria-hidden="true" />
        Retry
      </Button>
      {error ? (
        <span role="alert" className="text-xs text-destructive">
          {error}
        </span>
      ) : null}
    </span>
  );
}
