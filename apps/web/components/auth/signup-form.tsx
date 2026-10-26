"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import type { Session, SignupRequest } from "@/lib/types";
import {
  EMAIL_MAX_LENGTH,
  NAME_MAX_LENGTH,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  hasErrors,
  validateAgencyName,
  validateEmail,
  validateFields,
  validatePassword,
  validatePersonName,
} from "@/lib/validation";

type SignupField = keyof SignupRequest;
const FIELDS: readonly SignupField[] = ["agency_name", "name", "email", "password", "signup_code"];

export function SignupForm() {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<SignupField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const values = {
      agency_name: String(data.get("agency_name") ?? "").trim(),
      name: String(data.get("name") ?? "").trim(),
      email: String(data.get("email") ?? "").trim(),
      password: String(data.get("password") ?? ""),
    };
    const signupCode = String(data.get("signup_code") ?? "").trim();

    const errors = validateFields(values, {
      agency_name: validateAgencyName,
      name: validatePersonName,
      email: validateEmail,
      password: validatePassword,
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
      const body: SignupRequest = signupCode ? { ...values, signup_code: signupCode } : values;
      await api<Session>("/auth/signup", { method: "POST", body });
      // A new agency starts on Setup. It is not in the nav; Settings keeps a Setup tab.
      router.replace("/onboarding");
    } catch (error) {
      const result = formErrorsFrom(error, FIELDS);
      // 409: the email already has an account. Show it next to the email field.
      if (error instanceof ApiError && error.status === 409 && !result.fields.email) {
        result.fields.email = error.message;
        result.form = null;
      }
      // 403: signup is invite-only and the access code is missing or wrong.
      if (error instanceof ApiError && error.status === 403) {
        result.fields.signup_code = error.message;
        result.form = null;
      }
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
          <h1 className="text-xl font-semibold tracking-tight">Create your agency workspace</h1>
        </CardTitle>
        <CardDescription>You&apos;ll be the owner of this agency workspace.</CardDescription>
      </CardHeader>
      <CardContent>
        {/* method="post": a submit before hydration must never put credentials in the URL. */}
        <form method="post" noValidate onSubmit={handleSubmit}>
          <FieldGroup className="gap-5">
            <FormAlert message={formError} />
            <TextField
              id="signup-agency-name"
              name="agency_name"
              label="Agency name"
              autoComplete="organization"
              required
              maxLength={NAME_MAX_LENGTH}
              error={fieldErrors.agency_name}
            />
            <TextField
              id="signup-name"
              name="name"
              label="Your name"
              autoComplete="name"
              required
              maxLength={NAME_MAX_LENGTH}
              error={fieldErrors.name}
            />
            <TextField
              id="signup-email"
              name="email"
              type="email"
              label="Work email"
              autoComplete="email"
              required
              maxLength={EMAIL_MAX_LENGTH}
              error={fieldErrors.email}
            />
            <TextField
              id="signup-password"
              name="password"
              type="password"
              label="Password"
              autoComplete="new-password"
              required
              maxLength={PASSWORD_MAX_LENGTH}
              description={`At least ${PASSWORD_MIN_LENGTH} characters.`}
              error={fieldErrors.password}
            />
            <TextField
              id="signup-code"
              name="signup_code"
              label="Access code"
              autoComplete="off"
              maxLength={200}
              description="Only needed if you were given one."
              error={fieldErrors.signup_code}
            />
            <p className="text-sm text-muted-foreground">
              By creating a workspace you agree to the{" "}
              <Link href="/terms" className="font-medium text-foreground underline underline-offset-4">
                Terms
              </Link>{" "}
              and{" "}
              <Link href="/privacy" className="font-medium text-foreground underline underline-offset-4">
                Privacy Policy
              </Link>
              .
            </p>
            <SubmitButton pending={pending} pendingLabel="Creating workspace…" size="lg" className="w-full">
              Create workspace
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
