"use client";

import { CircleCheck } from "lucide-react";
import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField, focusFirstError } from "@/components/form";
import { CopyField } from "@/components/team/copy-field";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import { formatRelativeTime } from "@/lib/format";
import type { InviteCreateRequest, InviteCreated, InviteRole } from "@/lib/types";
import { EMAIL_MAX_LENGTH, validateEmail } from "@/lib/validation";

type InviteField = keyof InviteCreateRequest;
const FIELDS: readonly InviteField[] = ["email", "role"];

const ROLE_OPTIONS: ReadonlyArray<{ value: InviteRole; label: string }> = [
  { value: "recruiter", label: "Recruiter" },
  { value: "bench_sales", label: "Bench sales" },
  { value: "admin", label: "Admin" },
];

/** The API may return an absolute or a relative invite URL; show an absolute one. */
function toAbsoluteUrl(value: string): string {
  if (typeof window === "undefined") return value;
  try {
    return new URL(value, window.location.origin).toString();
  } catch {
    return value;
  }
}

function InviteCreatedNotice({ invite }: { invite: InviteCreated }) {
  return (
    <div role="status" className="space-y-3 rounded-lg border bg-muted/40 p-4">
      <p className="flex items-center gap-2 text-sm font-medium [overflow-wrap:anywhere]">
        <CircleCheck className="size-4 shrink-0 text-emerald-600" aria-hidden="true" />
        {invite.resent ? `New invite link sent to ${invite.email}` : `Invite sent to ${invite.email}`}
      </p>
      {invite.invite_url ? (
        <>
          <CopyField id="invite-link" label="Invite link" value={toAbsoluteUrl(invite.invite_url)} />
          <p className="text-sm text-muted-foreground">
            Email delivery is off in this environment, so share this link with {invite.email}. It
            expires {formatRelativeTime(invite.expires_at)}.
            {invite.resent ? " The previous link no longer works." : null}
          </p>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">
          We emailed {invite.email} a link to join. It expires {formatRelativeTime(invite.expires_at)}.
          {invite.resent ? " The previous link no longer works." : null}
        </p>
      )}
    </div>
  );
}

export function InviteForm({ onInvited }: { onInvited: (invite: InviteCreated) => void }) {
  const [pending, setPending] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<InviteField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [created, setCreated] = useState<InviteCreated | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const email = String(data.get("email") ?? "").trim();
    const picked = String(data.get("role"));
    const role = ROLE_OPTIONS.find((option) => option.value === picked)?.value ?? "recruiter";

    const emailError = validateEmail(email);
    const errors: Partial<Record<InviteField, string>> = emailError ? { email: emailError } : {};
    setFormError(null);
    setFieldErrors(errors);
    if (emailError) {
      focusFirstError(form, FIELDS, errors);
      return;
    }

    setPending(true);
    setCreated(null);
    try {
      const body: InviteCreateRequest = { email, role };
      const invite = await api<InviteCreated>("/invites", { method: "POST", body });
      setCreated(invite);
      form.reset();
      onInvited(invite);
    } catch (error) {
      const result = formErrorsFrom(error, FIELDS);
      // 409: the email is already on the team. Show it next to the email field.
      if (error instanceof ApiError && error.status === 409 && !result.fields.email) {
        result.fields.email = error.message;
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
    <section aria-labelledby="invite-teammate-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="invite-teammate-title">Invite teammate</h2>
          </CardTitle>
          <CardDescription>They&apos;ll get an email with a link to join your workspace.</CardDescription>
        </CardHeader>
        <CardContent className="gap-5">
          <form method="post" noValidate onSubmit={handleSubmit} className="space-y-4">
            <FormAlert message={formError} />
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
              <div className="min-w-0 flex-1">
                <TextField
                  id="invite-email"
                  name="email"
                  type="email"
                  label="Email address"
                  placeholder="name@youragency.com"
                  autoComplete="off"
                  required
                  maxLength={EMAIL_MAX_LENGTH}
                  error={fieldErrors.email}
                />
              </div>
              <Field data-invalid={fieldErrors.role ? true : undefined} className="sm:w-44">
                <FieldLabel htmlFor="invite-role">Role</FieldLabel>
                <NativeSelect
                  id="invite-role"
                  name="role"
                  defaultValue="recruiter"
                  className="w-full"
                  aria-invalid={fieldErrors.role ? true : undefined}
                  aria-describedby={fieldErrors.role ? "invite-role-error" : undefined}
                >
                  {ROLE_OPTIONS.map((option) => (
                    <NativeSelectOption key={option.value} value={option.value}>
                      {option.label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
                {fieldErrors.role ? <FieldError id="invite-role-error">{fieldErrors.role}</FieldError> : null}
              </Field>
            </div>
            <SubmitButton pending={pending} pendingLabel="Sending…">
              Send invite
            </SubmitButton>
          </form>
          {created ? <InviteCreatedNotice invite={created} /> : null}
        </CardContent>
      </Card>
    </section>
  );
}
