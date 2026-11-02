"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { api, formErrorsFrom } from "@/lib/api";
import { PASSWORD_MAX_LENGTH, hasErrors, required, validateFields } from "@/lib/validation";

interface MfaSetup {
  secret: string;
  otpauth_uri: string;
}

type CodeField = "code";
type DisableField = "password" | "code";

const CODE_FORMAT = "Enter the 6-digit code from your authenticator app.";

function validateCode(value: string): string | undefined {
  return /^\d{6}$/.test(value) ? undefined : CODE_FORMAT;
}

/** Two-step sign-in with an authenticator app. POST /auth/mfa/setup, /enable and /disable. */
export function TwoStepForm({ enabled: initiallyEnabled }: { enabled: boolean }) {
  const [enabled, setEnabled] = useState(initiallyEnabled);
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<CodeField | DisableField, string>>>({});

  function reset() {
    setFormError(null);
    setFieldErrors({});
    setMessage(null);
  }

  async function startSetup() {
    reset();
    setPending(true);
    try {
      setSetup(await api<MfaSetup>("/auth/mfa/setup", { method: "POST" }));
    } catch (error) {
      setFormError(formErrorsFrom(error, []).form);
    } finally {
      setPending(false);
    }
  }

  async function confirmSetup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const code = String(new FormData(form).get("code") ?? "").trim();
    const errors = validateFields({ code }, { code: validateCode });
    reset();
    setFieldErrors(errors);
    if (hasErrors(errors)) {
      focusFirstError(form, ["code"] as const, errors);
      return;
    }
    setPending(true);
    try {
      await api<void>("/auth/mfa/enable", { method: "POST", body: { code } });
      setSetup(null);
      setEnabled(true);
      setMessage("Two-step sign-in is on. You'll be asked for a code each time you sign in.");
    } catch (error) {
      const result = formErrorsFrom(error, ["code"] as const);
      setFieldErrors(result.fields);
      setFormError(result.form);
      focusFirstError(form, ["code"] as const, result.fields);
    } finally {
      setPending(false);
    }
  }

  async function turnOff(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const values = {
      password: String(data.get("password") ?? ""),
      code: String(data.get("code") ?? "").trim(),
    };
    const errors = validateFields(values, {
      password: required("Enter your password."),
      code: validateCode,
    });
    reset();
    setFieldErrors(errors);
    if (hasErrors(errors)) {
      focusFirstError(form, ["password", "code"] as const, errors);
      return;
    }
    setPending(true);
    try {
      await api<void>("/auth/mfa/disable", { method: "POST", body: values });
      setEnabled(false);
      setMessage("Two-step sign-in is off.");
      form.reset();
    } catch (error) {
      const result = formErrorsFrom(error, ["password", "code"] as const);
      setFieldErrors(result.fields);
      setFormError(result.form);
      focusFirstError(form, ["password", "code"] as const, result.fields);
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="two-step-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="two-step-title">Two-step sign-in</h2>
          </CardTitle>
          <CardDescription>
            Ask for a code from an authenticator app (Google Authenticator, Microsoft Authenticator or
            similar) each time you sign in with your password.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="max-w-md space-y-6">
            <FormAlert message={formError} />
            <p role="status" className={message ? "text-sm font-medium" : "sr-only"}>
              {message ?? ""}
            </p>

            {enabled ? (
              <form method="post" noValidate onSubmit={turnOff}>
                <FieldGroup className="gap-5">
                  <p className="text-sm">Two-step sign-in is on.</p>
                  <TextField
                    id="two-step-off-password"
                    name="password"
                    type="password"
                    label="Password"
                    autoComplete="current-password"
                    required
                    maxLength={PASSWORD_MAX_LENGTH}
                    error={fieldErrors.password}
                  />
                  <TextField
                    id="two-step-off-code"
                    name="code"
                    label="Code from your app"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    required
                    maxLength={6}
                    error={fieldErrors.code}
                  />
                  <SubmitButton pending={pending} pendingLabel="Turning off…" variant="outline">
                    Turn off two-step sign-in
                  </SubmitButton>
                </FieldGroup>
              </form>
            ) : setup ? (
              <div className="space-y-5">
                <ol className="list-decimal space-y-3 pl-5 text-sm">
                  <li>
                    In your authenticator app, add an account and enter this setup key:{" "}
                    <code className="break-all rounded bg-muted px-1.5 py-0.5 font-mono">{setup.secret}</code>
                  </li>
                  <li>
                    On a phone, you can also{" "}
                    <a href={setup.otpauth_uri} className="font-medium underline underline-offset-4">
                      open the setup link
                    </a>
                    .
                  </li>
                  <li>Enter the 6-digit code the app shows now.</li>
                </ol>
                <form method="post" noValidate onSubmit={confirmSetup}>
                  <FieldGroup className="gap-5">
                    <TextField
                      id="two-step-code"
                      name="code"
                      label="Code from your app"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      required
                      maxLength={6}
                      error={fieldErrors.code}
                    />
                    <SubmitButton pending={pending} pendingLabel="Checking…">
                      Turn on two-step sign-in
                    </SubmitButton>
                  </FieldGroup>
                </form>
              </div>
            ) : (
              <Button type="button" onClick={startSetup} disabled={pending}>
                {pending ? "Starting…" : "Set up two-step sign-in"}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
