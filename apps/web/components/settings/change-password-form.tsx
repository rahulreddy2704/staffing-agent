"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { FieldGroup } from "@/components/ui/field";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import { PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, hasErrors, validateFields, validatePassword } from "@/lib/validation";

type Field = "current_password" | "new_password";
const FIELDS: readonly Field[] = ["current_password", "new_password"];

/** POST /auth/change-password. Other signed-in devices are signed out; this one stays in. */
export function ChangePasswordForm() {
  const [pending, setPending] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<Field, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const values = {
      current_password: String(data.get("current_password") ?? ""),
      new_password: String(data.get("new_password") ?? ""),
    };
    const errors = validateFields(values, {
      current_password: (value) => (value ? undefined : "Enter your current password."),
      new_password: validatePassword,
    });
    setDone(false);
    setFormError(null);
    setFieldErrors(errors);
    if (hasErrors(errors)) {
      focusFirstError(form, FIELDS, errors);
      return;
    }
    setPending(true);
    try {
      await api<void>("/auth/change-password", { method: "POST", body: values });
      form.reset();
      setDone(true);
    } catch (error) {
      const result = formErrorsFrom(error, FIELDS);
      // 400: the current password is wrong.
      if (error instanceof ApiError && error.status === 400) {
        result.fields.current_password = error.message;
        result.form = null;
      }
      setFieldErrors(result.fields);
      setFormError(result.form);
      focusFirstError(form, FIELDS, result.fields);
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="change-password-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="change-password-title">Change password</h2>
          </CardTitle>
          <CardDescription>Every other signed-in device is signed out.</CardDescription>
        </CardHeader>
        <CardContent>
          <form method="post" noValidate onSubmit={handleSubmit} className="max-w-md">
            <FieldGroup className="gap-5">
              <FormAlert message={formError} />
              <p role="status" className={done ? "text-sm font-medium" : "sr-only"}>
                {done ? "Password changed." : ""}
              </p>
              <TextField
                id="current-password"
                name="current_password"
                type="password"
                label="Current password"
                autoComplete="current-password"
                required
                maxLength={PASSWORD_MAX_LENGTH}
                error={fieldErrors.current_password}
              />
              <TextField
                id="new-password"
                name="new_password"
                type="password"
                label="New password"
                autoComplete="new-password"
                required
                maxLength={PASSWORD_MAX_LENGTH}
                description={`At least ${PASSWORD_MIN_LENGTH} characters.`}
                error={fieldErrors.new_password}
              />
              <SubmitButton pending={pending} pendingLabel="Changing…">
                Change password
              </SubmitButton>
            </FieldGroup>
          </form>
        </CardContent>
      </Card>
    </section>
  );
}
