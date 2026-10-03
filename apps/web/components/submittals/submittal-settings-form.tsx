"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, formErrorsFrom } from "@/lib/api";

/** How long the same candidate can't go to the same client again. Owners and admins edit. */
export function SubmittalSettingsForm({ initial, canManage }: { initial: number; canManage: boolean }) {
  const [days, setDays] = useState(String(initial));
  const [pending, setPending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setFormError(null);
    setNotice(null);
    try {
      const saved = await api<{ duplicate_window_days: number }>("/submittals/settings", {
        method: "PATCH",
        body: { duplicate_window_days: Number(days) },
      });
      setDays(String(saved.duplicate_window_days));
      setNotice("Saved.");
    } catch (err) {
      setFormError(formErrorsFrom(err, []).form ?? "Couldn't save the settings.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Duplicate guard</h2>
        </CardTitle>
        <CardDescription>
          A candidate already submitted to a client can&apos;t be submitted to that client again within this many days.{" "}
          {canManage ? "This applies to everyone in your agency." : "Only owners and admins can change it."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={save} aria-label="Submittal settings">
          <fieldset disabled={!canManage || pending} className="space-y-1.5">
            <Label htmlFor="duplicate-window">Days</Label>
            <Input
              id="duplicate-window"
              type="number"
              min={1}
              max={365}
              required
              value={days}
              onChange={(event) => setDays(event.target.value)}
              className="w-32"
            />
          </fieldset>
          {canManage ? (
            <div className="mt-5 space-y-3">
              <FormAlert message={formError} />
              {notice ? (
                <p role="status" className="text-sm text-green-700 dark:text-green-500">
                  {notice}
                </p>
              ) : null}
              <SubmitButton pending={pending} pendingLabel="Saving…">
                Save submittal settings
              </SubmitButton>
            </div>
          ) : null}
        </form>
      </CardContent>
    </Card>
  );
}
