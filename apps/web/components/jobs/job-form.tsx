"use client";

import { useState, type ComponentProps, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField } from "@/components/form";
import { ClientSelect } from "@/components/jobs/client-select";
import { Button } from "@/components/ui/button";
import { Field, FieldLabel } from "@/components/ui/field";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { formErrorsFrom } from "@/lib/api";
import { WORK_AUTHORIZATION_LABELS, splitSkills } from "@/lib/candidates";
import { EMPLOYMENT_LABELS, PRIORITY_LABELS, REMOTE_LABELS } from "@/lib/jobs";
import type { Client, JobDetail, JobUpdateRequest, User, WorkAuthorization } from "@/lib/types";

const FIELDS = [
  "title", "client_id", "owner_user_id", "priority", "must_have_skills", "nice_to_have_skills",
  "min_years_experience", "remote_type", "city", "state", "employment_type", "duration_text",
  "start_date", "openings", "bill_rate", "pay_rate_min", "pay_rate_max", "rate_unit",
  "work_auth_allowed", "c2c_allowed", "interview_process", "description_raw",
] as const;
type FormField = (typeof FIELDS)[number];

function text(data: FormData, name: string): string | null {
  const value = String(data.get(name) ?? "").trim();
  return value === "" ? null : value;
}

function same(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((item, i) => item === b[i]);
  if (typeof a === "string" && typeof b === "string" && !Number.isNaN(Number(a)) && !Number.isNaN(Number(b))) {
    return Number(a) === Number(b);
  }
  return a === b;
}

/** Everything the form holds, as the API expects it. */
function values(data: FormData): JobUpdateRequest {
  const hasRate = ["bill_rate", "pay_rate_min", "pay_rate_max"].some((name) => text(data, name) !== null);
  const c2c = String(data.get("c2c_allowed") ?? "");
  return {
    title: text(data, "title"),
    client_id: text(data, "client_id"),
    owner_user_id: text(data, "owner_user_id"),
    priority: (text(data, "priority") ?? "normal") as JobUpdateRequest["priority"],
    must_have_skills: splitSkills(String(data.get("must_have_skills") ?? "")),
    nice_to_have_skills: splitSkills(String(data.get("nice_to_have_skills") ?? "")),
    min_years_experience: text(data, "min_years_experience"),
    remote_type: text(data, "remote_type") as JobUpdateRequest["remote_type"],
    city: text(data, "city"),
    state: text(data, "state"),
    employment_type: text(data, "employment_type") as JobUpdateRequest["employment_type"],
    duration_text: text(data, "duration_text"),
    start_date: text(data, "start_date"),
    openings: Number(text(data, "openings") ?? "1"),
    bill_rate: text(data, "bill_rate"),
    pay_rate_min: text(data, "pay_rate_min"),
    pay_rate_max: text(data, "pay_rate_max"),
    rate_unit: hasRate ? ((text(data, "rate_unit") ?? "hour") as JobUpdateRequest["rate_unit"]) : null,
    // Sorted like the API returns them, so an untouched form doesn't count as an edit.
    work_auth_allowed: data.getAll("work_auth_allowed").map(String).sort() as WorkAuthorization[],
    c2c_allowed: c2c === "yes" ? true : c2c === "no" ? false : null,
    interview_process: text(data, "interview_process"),
    description_raw: text(data, "description_raw"),
  };
}

interface JobFormProps {
  job?: JobDetail;
  clients: Client[];
  team: User[];
  /** Receives the fields to send: all filled ones for a new job, only changed ones for an edit. */
  onSubmit: (body: JobUpdateRequest) => Promise<void>;
  onCancel?: () => void;
  submitLabel: string;
}

export function JobForm({ job, clients, team, onSubmit, onCancel, submitLabel }: JobFormProps) {
  const [clientId, setClientId] = useState(job?.client?.id ?? "");
  const [pending, setPending] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<FormField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const all = values(new FormData(event.currentTarget));
    if (!all.title) {
      setErrors({ title: "Enter the job title." });
      return;
    }
    let body: JobUpdateRequest = all;
    if (job) {
      const current: Record<string, unknown> = { ...job, client_id: job.client?.id ?? null, owner_user_id: job.owner?.id ?? null };
      body = Object.fromEntries(Object.entries(all).filter(([key, value]) => !same(value, current[key]))) as JobUpdateRequest;
      // Rates travel together (their unit applies to all three).
      if (["bill_rate", "pay_rate_min", "pay_rate_max", "rate_unit"].some((key) => key in body)) {
        Object.assign(body, { bill_rate: all.bill_rate, pay_rate_min: all.pay_rate_min, pay_rate_max: all.pay_rate_max, rate_unit: all.rate_unit });
      }
    } else {
      body = Object.fromEntries(Object.entries(all).filter(([, value]) => value !== null && !(Array.isArray(value) && !value.length))) as JobUpdateRequest;
    }
    setErrors({});
    setFormError(null);
    setPending(true);
    try {
      await onSubmit(body);
    } catch (error) {
      const result = formErrorsFrom(error, FIELDS);
      setErrors(result.fields);
      setFormError(result.form);
    } finally {
      setPending(false);
    }
  }

  type Extra = Omit<ComponentProps<typeof TextField>, "id" | "name" | "label">;
  const field = (name: FormField, label: string, value: string | number | null | undefined, extra: Extra = {}) => (
    <TextField id={`job-${name}`} name={name} label={label} defaultValue={value ?? ""} error={errors[name]} {...extra} />
  );
  const select = (name: FormField, label: string, value: string, options: Record<string, string>, empty?: string) => (
    <Field data-invalid={errors[name] ? true : undefined}>
      <FieldLabel htmlFor={`job-${name}`}>{label}</FieldLabel>
      <NativeSelect id={`job-${name}`} name={name} defaultValue={value} className="w-full">
        {empty !== undefined ? <NativeSelectOption value="">{empty}</NativeSelectOption> : null}
        {Object.entries(options).map(([key, optionLabel]) => (
          <NativeSelectOption key={key} value={key}>
            {optionLabel}
          </NativeSelectOption>
        ))}
      </NativeSelect>
      {errors[name] ? <p className="text-sm text-destructive">{errors[name]}</p> : null}
    </Field>
  );
  const allowed = new Set(job?.work_auth_allowed ?? []);
  const owners = Object.fromEntries(team.filter((u) => u.is_active).map((u) => [u.id, u.name]));

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-6" aria-label={job ? "Edit job order" : "New job order"}>
      <FormAlert message={formError} />
      <fieldset className="grid gap-4 sm:grid-cols-2">
        <legend className="mb-2 text-sm font-medium">Job</legend>
        {field("title", "Job title", job?.title, { required: true, maxLength: 200 })}
        <ClientSelect clients={clients} value={clientId} onChange={setClientId} suggestedName={job?.suggested_client_name} />
        {select("owner_user_id", "Owner", job?.owner?.id ?? "", owners, "Unassigned")}
        {select("priority", "Priority", job?.priority ?? "normal", PRIORITY_LABELS)}
      </fieldset>
      <fieldset className="grid gap-4 sm:grid-cols-2">
        <legend className="mb-2 text-sm font-medium">Requirements</legend>
        {field("must_have_skills", "Must-have skills", job?.must_have_skills.join(", "), { description: "Separate with commas." })}
        {field("nice_to_have_skills", "Nice-to-have skills", job?.nice_to_have_skills.join(", "), { description: "Separate with commas." })}
        {field("min_years_experience", "Minimum years of experience", job?.min_years_experience, { type: "number", min: 0, max: 70, step: 0.5 })}
        {select("employment_type", "Employment type", job?.employment_type ?? "", EMPLOYMENT_LABELS, "Not specified")}
      </fieldset>
      <fieldset className="grid gap-4 sm:grid-cols-3">
        <legend className="mb-2 text-sm font-medium">Location</legend>
        {select("remote_type", "Work arrangement", job?.remote_type ?? "", REMOTE_LABELS, "Not specified")}
        {field("city", "City", job?.city, { maxLength: 100 })}
        {field("state", "State", job?.state, { maxLength: 100 })}
      </fieldset>
      <fieldset className="grid gap-4 sm:grid-cols-4">
        <legend className="mb-2 text-sm font-medium">Rates (USD)</legend>
        {field("bill_rate", "Bill rate", job?.bill_rate, { type: "number", min: 0, step: 0.01 })}
        {field("pay_rate_min", "Pay from", job?.pay_rate_min, { type: "number", min: 0, step: 0.01 })}
        {field("pay_rate_max", "Pay up to", job?.pay_rate_max, { type: "number", min: 0, step: 0.01 })}
        {select("rate_unit", "Per", job?.rate_unit ?? "hour", { hour: "Hour", year: "Year" })}
      </fieldset>
      <fieldset className="space-y-3">
        <legend className="mb-2 text-sm font-medium">Who can apply</legend>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          {Object.entries(WORK_AUTHORIZATION_LABELS)
            .filter(([value]) => value !== "other")
            .map(([value, label]) => (
              <label key={value} className="flex items-center gap-2 text-sm">
                <input type="checkbox" name="work_auth_allowed" value={value} defaultChecked={allowed.has(value as WorkAuthorization)} className="size-4 accent-primary" />
                {label}
              </label>
            ))}
        </div>
        <p className="text-xs text-muted-foreground">Leave all unchecked when the job order doesn&apos;t restrict work authorization.</p>
        <div className="max-w-xs">
          {select("c2c_allowed", "Corp-to-corp (C2C)", job?.c2c_allowed === true ? "yes" : job?.c2c_allowed === false ? "no" : "", { yes: "Allowed", no: "Not allowed" }, "Not specified")}
        </div>
      </fieldset>
      <fieldset className="grid gap-4 sm:grid-cols-3">
        <legend className="mb-2 text-sm font-medium">Details</legend>
        {field("openings", "Openings", job?.openings ?? 1, { type: "number", min: 1, max: 500 })}
        {field("duration_text", "Duration", job?.duration_text, { maxLength: 100, placeholder: "6 months, likely extension" })}
        {field("start_date", "Start date", job?.start_date, { type: "date" })}
      </fieldset>
      <Field>
        <FieldLabel htmlFor="job-interview_process">Interview process</FieldLabel>
        <textarea id="job-interview_process" name="interview_process" defaultValue={job?.interview_process ?? ""} rows={2} maxLength={2000} className="w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50" />
      </Field>
      {job ? (
        <Field>
          <FieldLabel htmlFor="job-description_raw">Original job description</FieldLabel>
          <textarea id="job-description_raw" name="description_raw" defaultValue={job.description_raw ?? ""} rows={8} maxLength={60000} className="w-full rounded-md border border-input bg-transparent px-2.5 py-2 font-mono text-xs shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50" />
        </Field>
      ) : null}
      {job ? <p className="text-xs text-muted-foreground">Fields you change here won&apos;t be overwritten if the job order is read again.</p> : null}
      <div className="flex gap-2">
        <SubmitButton pending={pending} pendingLabel="Saving…">
          {submitLabel}
        </SubmitButton>
        {onCancel ? (
          <Button type="button" variant="ghost" onClick={onCancel} disabled={pending}>
            Cancel
          </Button>
        ) : null}
      </div>
    </form>
  );
}
