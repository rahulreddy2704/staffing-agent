"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/error-state";
import { APP_NAME } from "@/lib/constants";

/** Catches failures outside the app shell, e.g. the API being unreachable in the (app) layout. */
export default function RootError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="flex min-h-svh items-center justify-center bg-muted px-4 py-10">
      <div className="w-full max-w-md">
        <ErrorState
          title={`We couldn't load ${APP_NAME}`}
          description="The service may be temporarily unavailable. Please try again in a moment."
          reset={reset}
        />
      </div>
    </main>
  );
}
