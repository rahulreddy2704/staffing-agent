"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import { APP_NAME } from "@/lib/constants";
import type { LoginRequest, Session } from "@/lib/types";
import { EMAIL_MAX_LENGTH, PASSWORD_MAX_LENGTH, hasErrors, required, validateEmail, validateFields } from "@/lib/validation";

type LoginField = keyof LoginRequest;
const FIELDS: readonly LoginField[] = ["email", "password", "otp"];
// The API's answer when the account has two-step sign-in and no code came with the password.
// Keep in sync with MFA_REQUIRED in apps/api/app/modules/auth/mfa.py.
const MFA_REQUIRED = "Enter the 6-digit code from your authenticator app to finish signing in.";

function validateCode(value: string): string | undefined {
  return /^\d{6}$/.test(value) ? undefined : "Enter the 6-digit code from your app.";
}

/** `nextPath` is already validated server-side with safeNextPath(). */
export function LoginForm({ nextPath }: { nextPath: string }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [needsCode, setNeedsCode] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<LoginField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (needsCode) document.getElementById("login-otp")?.focus();
  }, [needsCode]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const values: Record<LoginField, string> = {
      email: String(data.get("email") ?? "").trim(),
      password: String(data.get("password") ?? ""),
      otp: String(data.get("otp") ?? "").trim(),
    };

    const errors = validateFields(values, {
      email: validateEmail,
      password: required("Enter your password."),
      otp: needsCode ? validateCode : () => undefined,
    });
    setFormError(null);
    setFieldErrors(errors);
    if (hasErrors(errors)) {
      focusFirstError(form, FIELDS, errors);
      return;
    }

    setPending(true);
    try {
      // The API sets the httpOnly session cookie. The token in the body is ignored on purpose.
      const body: LoginRequest = {
        email: values.email,
        password: values.password,
        ...(needsCode ? { otp: values.otp } : {}),
      };
      await api<Session>("/auth/login", { method: "POST", body });
      // App routes are dynamic, so this renders fresh with the new cookie (no refresh needed).
      router.replace(nextPath);
    } catch (error) {
      if (error instanceof ApiError && error.message === MFA_REQUIRED) {
        // The password was right: ask for the code now, and keep the typed email and password.
        setNeedsCode(true);
        setFieldErrors({});
        setFormError("Enter the 6-digit code from your authenticator app.");
        setPending(false);
        return;
      }
      const result = formErrorsFrom(error, FIELDS);
      setFieldErrors(result.fields);
      setFormError(result.form);
      setPending(false);
      focusFirstError(form, FIELDS, result.fields);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
        </CardTitle>
        <CardDescription>Welcome back. Sign in to your agency workspace.</CardDescription>
      </CardHeader>
      <CardContent>
        {/* method="post": a submit before hydration must never put credentials in the URL. */}
        <form method="post" noValidate onSubmit={handleSubmit}>
          <FieldGroup className="gap-5">
            <FormAlert message={formError} />
            <TextField
              id="login-email"
              name="email"
              type="email"
              label="Email"
              autoComplete="email"
              required
              maxLength={EMAIL_MAX_LENGTH}
              error={fieldErrors.email}
            />
            <TextField
              id="login-password"
              name="password"
              type="password"
              label="Password"
              autoComplete="current-password"
              required
              maxLength={PASSWORD_MAX_LENGTH}
              error={fieldErrors.password}
            />
            {needsCode ? (
              <TextField
                id="login-otp"
                name="otp"
                label="Authenticator code"
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                maxLength={6}
                error={fieldErrors.otp}
              />
            ) : null}
            <SubmitButton pending={pending} pendingLabel="Signing in…" size="lg" className="w-full">
              Sign in
            </SubmitButton>
          </FieldGroup>
        </form>
      </CardContent>
      <CardFooter className="justify-center text-sm text-muted-foreground">
        <p>
          New to {APP_NAME}?{" "}
          <Link href="/signup" className="font-medium text-foreground underline underline-offset-4">
            Create an agency workspace
          </Link>
        </p>
      </CardFooter>
    </Card>
  );
}
