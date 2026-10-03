"use client";

import { CircleCheck, LoaderCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import type { UnsubscribeStatus } from "@/lib/outreach";

type State =
  | { status: "loading" }
  | { status: "ready"; info: UnsubscribeStatus }
  | { status: "invalid" }
  | { status: "error"; message: string };

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function Title({ children }: { children: string }) {
  return (
    <CardTitle>
      <h1 className="text-xl font-semibold tracking-tight [overflow-wrap:anywhere]">{children}</h1>
    </CardTitle>
  );
}

/** The link at the end of every outreach email (public, no sign-in). */
export function Unsubscribe({ token }: { token: string }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const path = `/unsubscribe/${encodeURIComponent(token)}`;

  useEffect(() => {
    const controller = new AbortController();
    api<UnsubscribeStatus>(path, { signal: controller.signal })
      .then((info) => setState({ status: "ready", info }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && (err.status === 404 || err.status === 422)) setState({ status: "invalid" });
        else setState({ status: "error", message: message(err) });
      });
    return () => controller.abort();
  }, [path, attempt]);

  async function unsubscribe() {
    setPending(true);
    setError(null);
    try {
      setState({ status: "ready", info: await api<UnsubscribeStatus>(path, { method: "POST" }) });
    } catch (err) {
      setError(message(err));
    } finally {
      setPending(false);
    }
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
    return (
      <Card>
        <CardHeader>
          <Title>This link doesn&apos;t work</Title>
          <CardDescription role="alert">It may be incomplete. Try the link in the email again, or reply to the email and ask to be removed.</CardDescription>
        </CardHeader>
      </Card>
    );
  }
  if (state.status === "error") {
    return (
      <Card>
        <CardHeader>
          <Title>We couldn&apos;t load this page</Title>
          <CardDescription role="alert">{state.message}</CardDescription>
        </CardHeader>
        <CardFooter>
          <Button
            onClick={() => {
              setState({ status: "loading" });
              setAttempt((current) => current + 1);
            }}
          >
            Try again
          </Button>
        </CardFooter>
      </Card>
    );
  }

  const { info } = state;
  if (info.unsubscribed) {
    return (
      <Card>
        <CardHeader>
          <Title>You&apos;re unsubscribed</Title>
          <CardDescription role="status" className="flex items-start gap-2">
            <CircleCheck className="mt-0.5 size-4 shrink-0 text-green-600" aria-hidden="true" />
            <span>
              You won&apos;t get more emails from {info.agency_name} at {info.address}.
            </span>
          </CardDescription>
        </CardHeader>
      </Card>
    );
  }
  return (
    <Card>
      <CardHeader>
        <Title>{`Unsubscribe from ${info.agency_name}`}</Title>
        <CardDescription>
          Stop job emails from {info.agency_name} to {info.address}.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <Button className="w-full" onClick={unsubscribe} disabled={pending}>
          {pending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {pending ? "Unsubscribing…" : "Unsubscribe"}
        </Button>
      </CardContent>
    </Card>
  );
}
