"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/error-state";

/** Page-level failures inside the app shell (the sidebar stays usable). */
export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <ErrorState
      title="Something went wrong"
      description="We couldn't load this page. Please try again."
      reset={reset}
    />
  );
}
