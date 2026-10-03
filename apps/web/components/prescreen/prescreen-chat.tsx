"use client";

import { LoaderCircle, SendHorizontal } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import type { PublicScreen } from "@/lib/prescreen";
import { cn } from "@/lib/utils";

type State = { status: "loading" } | { status: "ready"; screen: PublicScreen } | { status: "invalid" } | { status: "error"; message: string };

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function Notice({ title, children, onRetry }: { title: string; children: string; onRetry?: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        </CardTitle>
        <CardDescription role="alert">{children}</CardDescription>
      </CardHeader>
      {onRetry ? (
        <CardFooter>
          <Button onClick={onRetry}>Try again</Button>
        </CardFooter>
      ) : null}
    </Card>
  );
}

/** The candidate's pre-screen chat at /s/[token] (public, no sign-in, phone first). */
export function PrescreenChat({ token }: { token: string }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const path = `/screens/${encodeURIComponent(token)}`;

  useEffect(() => {
    const controller = new AbortController();
    api<PublicScreen>(path, { signal: controller.signal })
      .then((screen) => setState({ status: "ready", screen }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && (err.status === 404 || err.status === 422)) setState({ status: "invalid" });
        else setState({ status: "error", message: message(err) });
      });
    return () => controller.abort();
  }, [path, attempt]);

  const turns = state.status === "ready" ? state.screen.turns.length : 0;
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [turns]);

  /** `typed`: keep the phone keyboard open for the next answer. */
  async function send(text: string, typed = false) {
    const answer = text.trim();
    if (!answer || pending) return;
    setPending(true);
    setError(null);
    try {
      const screen = await api<PublicScreen>(`${path}/answers`, { method: "POST", body: { text: answer } });
      setState({ status: "ready", screen });
      setDraft("");
    } catch (err) {
      // Closed or expired meanwhile (another tab, the link's days ran out): show that state.
      if (err instanceof ApiError && err.status === 409) {
        const screen = await api<PublicScreen>(path).catch(() => null);
        if (screen) setState({ status: "ready", screen });
        if (screen && screen.status !== "active") return;
      }
      setError(message(err));
    } finally {
      setPending(false);
      if (typed) inputRef.current?.focus();
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send(draft, true);
  }

  if (state.status === "loading") {
    return (
      <Card aria-busy="true">
        <CardHeader>
          <Skeleton className="h-6 w-3/4" />
          <Skeleton className="h-4 w-1/2" />
        </CardHeader>
        <p role="status" className="sr-only">
          Loading…
        </p>
      </Card>
    );
  }
  if (state.status === "invalid") {
    return <Notice title="This link doesn't work">It may be incomplete. Try the link in the message again, or reply to your recruiter.</Notice>;
  }
  if (state.status === "error") {
    return (
      <Notice
        title="We couldn't load this page"
        onRetry={() => {
          setState({ status: "loading" });
          setAttempt((current) => current + 1);
        }}
      >
        {state.message}
      </Notice>
    );
  }

  const { screen } = state;
  const active = screen.status === "active";
  const progress = screen.total ? Math.round((screen.answered / screen.total) * 100) : 0;
  return (
    <div className="flex min-h-svh flex-col">
      <header className="sticky top-0 z-10 border-b bg-background/95 px-4 py-3 backdrop-blur">
        <p className="text-xs text-muted-foreground">{screen.agency_name}</p>
        <h1 className="text-base leading-tight font-semibold [overflow-wrap:anywhere]">{screen.job_title}: quick questions</h1>
        <div className="mt-2 flex items-center gap-2">
          <div
            className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted"
            role="progressbar"
            aria-label="Progress"
            aria-valuemin={0}
            aria-valuemax={screen.total}
            aria-valuenow={screen.answered}
          >
            <div className="h-full rounded-full bg-primary transition-[width]" style={{ width: `${progress}%` }} />
          </div>
          <span className="text-xs text-muted-foreground tabular-nums">
            {screen.answered} of {screen.total}
          </span>
        </div>
      </header>

      <ol className="flex-1 space-y-3 px-4 py-4" aria-label="Chat" aria-live="polite">
        {screen.turns.map((turn, index) => (
          <li key={index} className={cn("flex", turn.role === "candidate" ? "justify-end" : "justify-start")}>
            <p
              className={cn(
                "max-w-[85%] rounded-2xl px-3.5 py-2 text-[15px] leading-snug whitespace-pre-wrap [overflow-wrap:anywhere]",
                turn.role === "candidate" ? "rounded-br-sm bg-primary text-primary-foreground" : "rounded-bl-sm bg-muted",
              )}
            >
              <span className="sr-only">{turn.role === "candidate" ? "You: " : `${screen.agency_name}: `}</span>
              {turn.body}
            </p>
          </li>
        ))}
      </ol>
      <div ref={endRef} />

      <footer className="sticky bottom-0 border-t bg-background px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        {error ? (
          <p role="alert" className="mb-2 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        {active ? (
          <>
            {screen.options.length ? (
              <div className="mb-2 flex flex-wrap gap-2" role="group" aria-label="Quick answers">
                {screen.options.map((option) => (
                  <Button key={option} type="button" variant="outline" size="sm" className="min-h-10 rounded-full px-4" disabled={pending} onClick={() => void send(option)}>
                    {option}
                  </Button>
                ))}
              </div>
            ) : null}
            <form onSubmit={submit} aria-label="Answer" className="flex items-center gap-2">
              <Input
                ref={inputRef}
                aria-label="Your answer"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                maxLength={1000}
                placeholder="Type your answer"
                autoComplete="off"
                enterKeyHint="send"
                className="h-11 text-base"
                // Read-only, not disabled, while sending: disabling drops focus and closes the
                // phone's keyboard after every answer.
                readOnly={pending}
                aria-busy={pending || undefined}
              />
              <Button type="submit" size="icon" className="size-11 shrink-0" disabled={pending || !draft.trim()} aria-label="Send answer">
                {pending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <SendHorizontal aria-hidden="true" />}
              </Button>
            </form>
          </>
        ) : (
          <p role="status" className="py-1 text-center text-sm text-muted-foreground">
            {screen.status === "expired" ? "This link has expired. Reply to your recruiter's message instead." : "All done. You can close this page."}
          </p>
        )}
      </footer>
    </div>
  );
}
