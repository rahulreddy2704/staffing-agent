"use client";

import { LoaderCircle, RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";

const POLL_MS = 3000;

/** "Refresh all hotlists", and a status line that reloads the page while a refresh is queued. */
export function RefreshHotlists({ refreshing }: { refreshing: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!refreshing) return;
    const timer = window.setInterval(() => router.refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [refreshing, router]);

  async function refresh() {
    setBusy(true);
    setError(null);
    try {
      await api("/hotlists/refresh", { method: "POST" });
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <Button variant="outline" onClick={refresh} disabled={busy || refreshing}>
        {busy || refreshing ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <RotateCw aria-hidden="true" />}
        Refresh all hotlists
      </Button>
      {refreshing ? (
        <p role="status" className="text-xs text-muted-foreground">
          Refreshing… new jobs show up in a minute or two.
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
