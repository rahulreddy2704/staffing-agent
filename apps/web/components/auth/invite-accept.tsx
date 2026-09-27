"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { RelativeTime } from "@/components/relative-time";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import { DEFAULT_APP_PATH } from "@/lib/constants";
import { roleWithArticle } from "@/lib/format";
import type { InviteAcceptRequest, InvitePreview, InvitePreviewRequest, Session } from "@/lib/types";
import {
  NAME_MAX_LENGTH,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  hasErrors,
  validateFields,
  validatePassword,
  validatePersonName,
} from "@/lib/validation";

const INVALID_INVITE_MESSAGE = "This invite link is invalid or has expired.";

type PreviewState =
  | { status: "loading" }
  | { status: "ready"; preview: InvitePreview }
  | { status: "invalid"; message: string }
  | { status: "error"; message: string };

/** 404 is the contract's "invalid or expired" answer; the message comes from the API. */
function invalidInviteMessage(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  if (error.status === 404) return error.message;
  if (error.status === 410) return INVALID_INVITE_MESSAGE;
  return null;
}

export function InviteAccept({ token }: { token: string }) {
  const [state, setState] = useState<PreviewState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const body: InvitePreviewRequest = { token };
    api<InvitePreview>("/invites/preview", { method: "POST", body, signal: controller.signal })
      .then((preview) => setState({ status: "ready", preview }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const invalid = invalidInviteMessage(error);
        if (invalid || (error instanceof ApiError && error.status === 422)) {
          setState({ status: "invalid", message: invalid ?? INVALID_INVITE_MESSAGE });
        } else {
          const message = error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
          setState({ status: "error", message });
        }
      });
    return () => controller.abort();
  }, [token, attempt]);

  if (state.status === "loading") return <InviteLoading />;
  if (state.status === "invalid") return <InviteUnavailable message={state.message} />;
  if (state.status === "error") {
    return (
      <InviteLoadError
        message={state.message}
        onRetry={() => {
          setState({ status: "loading" });
          setAttempt((current) => current + 1);
        }}
      />
    );
  }
  return (
    <AcceptInviteForm
      token={token}
      preview={state.preview}
      onInvalid={(message) => setState({ status: "invalid", message })}
    />
  );
}

type AcceptField = "name" | "password";
const ACCEPT_FIELDS: readonly AcceptField[] = ["name", "password"];

interface AcceptInviteFormProps {
  token: string;
  preview: InvitePreview;
  onInvalid: (message: string) => void;
}

function AcceptInviteForm({ token, preview, onInvalid }: AcceptInviteFormProps) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<AcceptField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [accountExists, setAccountExists] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const values: Record<AcceptField, string> = {
      name: String(data.get("name") ?? "").trim(),
      password: String(data.get("password") ?? ""),
    };

    const errors = validateFields(values, { name: validatePersonName, password: validatePassword });
    setFormError(null);
    setAccountExists(false);
    setFieldErrors(errors);
    if (hasErrors(errors)) {
      focusFirstError(form, ACCEPT_FIELDS, errors);
      return;
    }

    setPending(true);
    try {
      // The API sets the httpOnly session cookie. The token in the body is ignored on purpose.
      const body: InviteAcceptRequest = { token, ...values };
      await api<Session>("/invites/accept", { method: "POST", body });
      router.replace(DEFAULT_APP_PATH);
    } catch (error) {
      setPending(false);
      const invalid = invalidInviteMessage(error);
      if (invalid) {
        onInvalid(invalid);
        return;
      }
      if (error instanceof ApiError && error.status === 409) {
        setAccountExists(true);
        setFormError(error.message);
        return;
      }
      const result = formErrorsFrom(error, ACCEPT_FIELDS);
      setFieldErrors(result.fields);
      setFormError(result.form);
      focusFirstError(form, ACCEPT_FIELDS, result.fields);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h1 className="text-xl font-semibold tracking-tight [overflow-wrap:anywhere]">
            Join {preview.agency_name} as {roleWithArticle(preview.role)}
          </h1>
        </CardTitle>
        <CardDescription>
          Create your account to get started. This invite expires <RelativeTime value={preview.expires_at} />.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form method="post" noValidate onSubmit={handleSubmit}>
          <FieldGroup className="gap-5">
            <FormAlert message={formError}>
              {accountExists ? (
                <p>
                  <Link href="/login">Sign in instead</Link>
                </p>
              ) : null}
            </FormAlert>
            <TextField
              id="invite-email"
              name="email"
              type="email"
              label="Email"
              value={preview.email}
              readOnly
              autoComplete="username"
              description="You'll sign in with this email."
              className="bg-muted"
            />
            <TextField
              id="invite-name"
              name="name"
              label="Your name"
              autoComplete="name"
              required
              maxLength={NAME_MAX_LENGTH}
              error={fieldErrors.name}
            />
            <TextField
              id="invite-password"
              name="password"
              type="password"
              label="Password"
              autoComplete="new-password"
              required
              maxLength={PASSWORD_MAX_LENGTH}
              description={`At least ${PASSWORD_MIN_LENGTH} characters.`}
              error={fieldErrors.password}
            />
            <SubmitButton pending={pending} pendingLabel="Joining…" size="lg" className="w-full">
              Accept invite
            </SubmitButton>
          </FieldGroup>
        </form>
      </CardContent>
      <CardFooter className="justify-center text-sm text-muted-foreground">
        <p>
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-foreground underline underline-offset-4">
            Sign in
          </Link>
        </p>
      </CardFooter>
    </Card>
  );
}

function InviteLoading() {
  return (
    <Card aria-busy="true">
      <CardHeader>
        <Skeleton className="h-6 w-3/4" />
        <Skeleton className="h-4 w-1/2" />
      </CardHeader>
      <CardContent className="gap-4">
        <Skeleton className="h-9 w-full" />
        <Skeleton className="h-9 w-full" />
        <Skeleton className="h-9 w-full" />
      </CardContent>
      <p role="status" className="sr-only">
        Loading your invite…
      </p>
    </Card>
  );
}

function InviteUnavailable({ message }: { message: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h1 className="text-xl font-semibold tracking-tight">This invite can&apos;t be used</h1>
        </CardTitle>
        <CardDescription role="alert">{message}</CardDescription>
      </CardHeader>
      <CardContent>
        <p className="text-sm text-muted-foreground">
          Ask the person who invited you to send a new invite link.
        </p>
      </CardContent>
      <CardFooter>
        <Button asChild className="w-full">
          <Link href="/login">Go to sign in</Link>
        </Button>
      </CardFooter>
    </Card>
  );
}

function InviteLoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h1 className="text-xl font-semibold tracking-tight">We couldn&apos;t load this invite</h1>
        </CardTitle>
        <CardDescription role="alert">{message}</CardDescription>
      </CardHeader>
      <CardFooter className="gap-2">
        <Button onClick={onRetry}>Try again</Button>
        <Button asChild variant="outline">
          <Link href="/login">Go to sign in</Link>
        </Button>
      </CardFooter>
    </Card>
  );
}
