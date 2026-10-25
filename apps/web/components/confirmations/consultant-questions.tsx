"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { ANSWER_LABELS, type Answer, type PublicConfirmation } from "@/lib/confirmations";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Your answers could not be saved.";
}

/**
 * The consultant's quick questions, on their phone. One tap per point. No contact details or
 * vendor name are shown: only the agency, the role and the four questions.
 */
export function ConsultantQuestions({ token }: { token: string }) {
  const path = `/confirm/${encodeURIComponent(token)}`;
  const [data, setData] = useState<PublicConfirmation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<PublicConfirmation>(path)
      .then(setData)
      .catch((err: unknown) => setError(err instanceof ApiError ? err.message : "This link is not valid."));
  }, [path]);

  async function answer(key: string, value: Answer) {
    setBusy(true);
    setError(null);
    try {
      setData(await api<PublicConfirmation>(`${path}/answers`, { method: "POST", body: { [key]: value } }));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  if (!data) {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        {error ?? "Loading…"}
      </p>
    );
  }

  const done = data.answered === data.total;
  return (
    <section className="space-y-6" aria-busy={busy}>
      <header className="space-y-1">
        <p className="text-sm text-muted-foreground">{data.agency_name}</p>
        <h1 className="text-xl font-semibold">{data.role_title}: quick questions</h1>
        <p className="text-sm text-muted-foreground">
          {data.answered} of {data.total} answered
        </p>
      </header>

      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <ol className="space-y-4">
        {data.items.map((item) => (
          <li key={item.key} className="space-y-2 rounded-lg border p-4">
            <p className="font-medium">{item.label}</p>
            <div role="group" aria-label={item.label} className="grid grid-cols-3 gap-2">
              {(Object.keys(ANSWER_LABELS) as Answer[]).map((value) => (
                <Button
                  key={value}
                  type="button"
                  variant={item.answer === value ? "default" : "outline"}
                  aria-pressed={item.answer === value}
                  disabled={busy}
                  onClick={() => void answer(item.key, value)}
                >
                  {ANSWER_LABELS[value]}
                </Button>
              ))}
            </div>
          </li>
        ))}
      </ol>

      {done ? (
        <p role="status" className="text-sm">
          Thanks. Your recruiter has your answers.
        </p>
      ) : null}
    </section>
  );
}
