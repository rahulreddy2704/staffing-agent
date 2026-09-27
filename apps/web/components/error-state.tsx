"use client";

import { CircleAlert, RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { Button } from "@/components/ui/button";

interface ErrorStateProps {
  title: string;
  description: string;
  reset: () => void;
}

/** Shared body for error.tsx boundaries: re-fetches server data, then re-renders the segment. */
export function ErrorState({ title, description, reset }: ErrorStateProps) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  function retry() {
    startTransition(() => {
      router.refresh();
      reset();
    });
  }

  return (
    <div className="flex flex-col items-center gap-4 rounded-xl border border-dashed bg-card px-6 py-16 text-center">
      <span className="flex size-10 items-center justify-center rounded-lg bg-destructive/10 text-destructive">
        <CircleAlert className="size-5" aria-hidden="true" />
      </span>
      <div className="max-w-sm space-y-1">
        <h1 className="text-lg font-semibold">{title}</h1>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <Button onClick={retry} disabled={pending}>
        <RotateCw className={pending ? "animate-spin" : undefined} aria-hidden="true" />
        Try again
      </Button>
    </div>
  );
}
