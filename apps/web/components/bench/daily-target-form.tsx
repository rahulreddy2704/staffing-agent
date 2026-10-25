"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";

/** Admins set the agency's daily submission target. Recruiters see it, read only. */
export function DailyTargetForm({ target }: { target: number }) {
  const router = useRouter();
  const [value, setValue] = useState(String(target));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await api("/bench/my-day/target", { method: "PATCH", body: { target: Number(value) } });
      setSaved(true);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The target could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="flex flex-wrap items-end gap-3">
      <div className="space-y-1">
        <label htmlFor="daily-target" className="block text-sm font-medium">
          Daily submission target
        </label>
        <input
          id="daily-target"
          type="number"
          min={0}
          max={50}
          className="h-10 w-28 rounded-md border bg-background px-3 text-sm"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          required
        />
      </div>
      <Button type="submit" disabled={busy}>
        Save target
      </Button>
      {saved ? <p role="status" className="text-sm text-muted-foreground">Saved.</p> : null}
      {error ? (
        <Alert variant="destructive" className="w-full">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}
    </form>
  );
}
