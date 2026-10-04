"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import type { PasswordResetPreview } from "@/lib/types";
import { PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, validatePassword } from "@/lib/validation";

const INVALID = "This reset link is invalid, used or expired. Ask your admin for a new one.";

type State =
  | { status: "loading" }
  | { status: "ready"; preview: PasswordResetPreview }
  | { status: "invalid"; message: string }
  | { status: "done" };

function errorMessage(error: unknown): string {
  return error instanceof ApiError && error.status !== 422 ? error.message : INVALID;
}

export function PasswordReset({ token }: { token: string }) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    api<PasswordResetPreview>("/password-resets/preview", { method: "POST", body: { token }, signal: controller.signal })
      .then((preview) => setState({ status: "ready", preview }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setState({ status: "invalid", message: errorMessage(error) });
      });
    return () => controller.abort();
  }, [token]);

  if (state.status === "loading") {
    return (
      <Card aria-busy="true">
        <CardHeader>
          <Skeleton className="h-6 w-2/3" />
        </CardHeader>
        <CardContent>
          <Skeleton className="h-24 w-full" />
        </CardContent>
      </Card>
    );
  }
  if (state.status === "invalid" || state.status === "done") {
    const done = state.status === "done";
    return (
      <Card>
        <CardHeader>
          <CardTitle>
            <h1 className="text-xl font-semibold tracking-tight">{done ? "Password changed" : "Link not valid"}</h1>
          </CardTitle>
          <CardDescription>{done ? "Sign in with your new password." : state.message}</CardDescription>
        </CardHeader>
        <CardContent>
          <Link href="/login" className="text-sm font-medium underline underline-offset-4">
            Go to sign in
          </Link>
        </CardContent>
      </Card>
    );
  }
  return (
    <ResetForm
      token={token}
      preview={state.preview}
      onDone={() => setState({ status: "done" })}
      onInvalid={(message) => setState({ status: "invalid", message })}
    />
  );
}

interface ResetFormProps {
  token: string;
  preview: PasswordResetPreview;
  onDone: () => void;
  onInvalid: (message: string) => void;
}

function ResetForm({ token, preview, onDone, onInvalid }: ResetFormProps) {
  const [pending, setPending] = useState(false);
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const password = String(new FormData(form).get("password") ?? "");
    const error = validatePassword(password);
    setFieldError(error);
    setFormError(null);
    if (error) {
      focusFirstError(form, ["password"], { password: error });
      return;
    }
    setPending(true);
    try {
      await api<void>("/password-resets/complete", { method: "POST", body: { token, password } });
      onDone();
    } catch (err) {
      setPending(false);
      if (err instanceof ApiError && err.status === 404) {
        onInvalid(err.message);
        return;
      }
      const result = formErrorsFrom(err, ["password"]);
      setFieldError(result.fields.password);
      setFormError(result.form);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h1 className="text-xl font-semibold tracking-tight [overflow-wrap:anywhere]">Set a new password</h1>
        </CardTitle>
        <CardDescription className="[overflow-wrap:anywhere]">
          For {preview.email} at {preview.agency_name}. The link works once.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form method="post" noValidate onSubmit={handleSubmit}>
          <FieldGroup className="gap-5">
            <FormAlert message={formError} />
            <input type="email" name="email" value={preview.email} autoComplete="username" readOnly hidden />
            <TextField
              id="reset-password"
              name="password"
              type="password"
              label="New password"
              autoComplete="new-password"
              required
              maxLength={PASSWORD_MAX_LENGTH}
              description={`At least ${PASSWORD_MIN_LENGTH} characters.`}
              error={fieldError}
            />
            <SubmitButton pending={pending} pendingLabel="Saving…" size="lg" className="w-full">
              Set password
            </SubmitButton>
          </FieldGroup>
        </form>
      </CardContent>
    </Card>
  );
}
