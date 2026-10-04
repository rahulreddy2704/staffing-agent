"use client";

import { useState, type ComponentProps, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Field, FieldError, FieldLabel } from "@/components/ui/field";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api, formErrorsFrom } from "@/lib/api";
import { STATUS_LABELS, WORK_AUTHORIZATION_LABELS, splitSkills } from "@/lib/candidates";
import type { Candidate, CandidateUpdateRequest } from "@/lib/types";

const FIELDS = [
  "full_name",
  "title",
  "emails",
  "phones",
  "linkedin_url",
  "city",
  "state",
  "country",
  "work_authorization",
  "status",
  "skills",
  "years_experience",
  "rate_expectation",
  "availability",
  "source_detail",
  "summary",
] as const;
type FormField = (typeof FIELDS)[number];

function list(value: FormDataEntryValue | null): string[] {
  return String(value ?? "")
    .split(/[\n,;]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function textOrNull(value: FormDataEntryValue | null): string | null {
  const text = String(value ?? "").trim();
  return text === "" ? null : text;
}

function sameList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, i) => item === b[i]);
}

/** Only the fields that changed, so the API locks just those against later parses. */
function changes(candidate: Candidate, data: FormData): CandidateUpdateRequest {
  const next: CandidateUpdateRequest = {};
  const scalar = ["full_name", "title", "linkedin_url", "city", "state", "country", "availability", "source_detail", "summary"] as const;
  for (const field of scalar) {
    const value = textOrNull(data.get(field));
    if (value !== candidate[field]) Object.assign(next, { [field]: value });
  }
  const emails = list(data.get("emails"));
  if (!sameList(emails, candidate.emails)) next.emails = emails;
  const phones = list(data.get("phones"));
  if (!sameList(phones, candidate.phones)) next.phones = phones;
  const skills = splitSkills(String(data.get("skills") ?? ""));
  if (!sameList(skills, candidate.skills)) next.skills = skills;

  const auth = textOrNull(data.get("work_authorization")) as Candidate["work_authorization"];
  if (auth !== candidate.work_authorization) next.work_authorization = auth;
  const status = String(data.get("status")) as Candidate["status"];
  if (status !== candidate.status) next.status = status;
  const years = textOrNull(data.get("years_experience"));
  if ((years === null ? null : Number(years)) !== (candidate.years_experience === null ? null : Number(candidate.years_experience))) {
    next.years_experience = years;
  }
  const rate = textOrNull(data.get("rate_expectation"));
  const unit = rate === null ? null : (String(data.get("rate_unit")) as Candidate["rate_unit"]);
  const rateChanged =
    (rate === null ? null : Number(rate)) !== (candidate.rate_expectation === null ? null : Number(candidate.rate_expectation)) ||
    unit !== candidate.rate_unit;
  if (rateChanged) {
    next.rate_expectation = rate;
    next.rate_unit = unit;
  }
  for (const flag of ["sms_opt_in", "email_opt_out"] as const) {
    const checked = data.get(flag) === "on";
    if (checked !== candidate[flag]) next[flag] = checked;
  }
  return next;
}

export function ProfileForm({
  candidate,
  onSaved,
  onCancel,
}: {
  candidate: Candidate;
  onSaved: (candidate: Candidate) => void;
  onCancel: () => void;
}) {
  const [pending, setPending] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<FormField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = changes(candidate, new FormData(event.currentTarget));
    setErrors({});
    setFormError(null);
    if (Object.keys(body).length === 0) {
      onCancel();
      return;
    }
    setPending(true);
    try {
      onSaved(await api<Candidate>(`/candidates/${candidate.id}`, { method: "PATCH", body }));
    } catch (error) {
      const result = formErrorsFrom(error, FIELDS);
      setErrors(result.fields);
      setFormError(result.form ?? (error instanceof ApiError && error.status === 409 ? error.message : null));
      setPending(false);
    }
  }

  type Extra = Omit<ComponentProps<typeof TextField>, "id" | "name" | "label">;
  const field = (name: FormField, label: string, value: string | null, extra: Extra = {}) => (
    <TextField id={`edit-${name}`} name={name} label={label} defaultValue={value ?? ""} error={errors[name]} {...extra} />
  );

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-5" aria-label="Edit candidate">
      <FormAlert message={formError} />
      <div className="grid gap-4 sm:grid-cols-2">
        {field("full_name", "Name", candidate.full_name, { required: true, maxLength: 200 })}
        {field("title", "Title", candidate.title, { maxLength: 200 })}
        {field("emails", "Emails", candidate.emails.join(", "), { description: "Separate several with commas. The first is primary." })}
        {field("phones", "Phone numbers", candidate.phones.join(", "), { description: "US numbers can be written any way." })}
        {field("linkedin_url", "LinkedIn URL", candidate.linkedin_url, { maxLength: 300 })}
        {field("availability", "Availability", candidate.availability, { maxLength: 200, placeholder: "2 weeks notice" })}
        {field("city", "City", candidate.city, { maxLength: 100 })}
        <div className="grid grid-cols-2 gap-3">
          {field("state", "State", candidate.state, { maxLength: 100 })}
          {field("country", "Country", candidate.country, { maxLength: 100 })}
        </div>
        <Field data-invalid={errors.work_authorization ? true : undefined}>
          <FieldLabel htmlFor="edit-work_authorization">Work authorization</FieldLabel>
          <NativeSelect id="edit-work_authorization" name="work_authorization" defaultValue={candidate.work_authorization ?? ""} className="w-full">
            <NativeSelectOption value="">Not stated</NativeSelectOption>
            {Object.entries(WORK_AUTHORIZATION_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
          {errors.work_authorization ? <FieldError>{errors.work_authorization}</FieldError> : null}
        </Field>
        <Field>
          <FieldLabel htmlFor="edit-status">Status</FieldLabel>
          <NativeSelect id="edit-status" name="status" defaultValue={candidate.status} className="w-full">
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        {field("years_experience", "Years of experience", candidate.years_experience, { type: "number", min: 0, max: 70, step: 0.1 })}
        <div className="grid grid-cols-[1fr_auto] items-start gap-3">
          {field("rate_expectation", "Desired rate (USD)", candidate.rate_expectation, { type: "number", min: 0, step: 0.01 })}
          <Field>
            <FieldLabel htmlFor="edit-rate_unit">Per</FieldLabel>
            <NativeSelect id="edit-rate_unit" name="rate_unit" defaultValue={candidate.rate_unit ?? "hour"}>
              <NativeSelectOption value="hour">Hour</NativeSelectOption>
              <NativeSelectOption value="year">Year</NativeSelectOption>
            </NativeSelect>
          </Field>
        </div>
        {field("source_detail", "Source", candidate.source_detail, { maxLength: 200, placeholder: "Referral, Dice, LinkedIn…" })}
      </div>
      {field("skills", "Skills", candidate.skills.join(", "), { description: "Separate skills with commas." })}
      <Field data-invalid={errors.summary ? true : undefined}>
        <FieldLabel htmlFor="edit-summary">Summary</FieldLabel>
        <textarea
          id="edit-summary"
          name="summary"
          defaultValue={candidate.summary ?? ""}
          maxLength={2000}
          rows={4}
          className="w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        />
        {errors.summary ? <FieldError>{errors.summary}</FieldError> : null}
      </Field>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Contact preferences</legend>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" name="sms_opt_in" defaultChecked={candidate.sms_opt_in} className="mt-0.5 size-4 accent-primary" />
          <span>
            Consented to text messages
            <span className="block text-muted-foreground">
              I confirm our agency holds the written consent required to text this person.
            </span>
          </span>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="email_opt_out" defaultChecked={candidate.email_opt_out} className="size-4 accent-primary" />
          Opted out of email
        </label>
      </fieldset>
      <p className="text-xs text-muted-foreground">Fields you change here won&apos;t be overwritten by later resumes or imports.</p>
      <div className="flex gap-2">
        <SubmitButton pending={pending} pendingLabel="Saving…">
          Save changes
        </SubmitButton>
        <Button type="button" variant="ghost" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
