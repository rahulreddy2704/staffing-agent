"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Field, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import { TAX_TERM_LABELS } from "@/lib/bench";
import { WORK_AUTHORIZATION_LABELS } from "@/lib/candidates";
import { APPLY_METHOD_LABELS, type RequirementDetail } from "@/lib/requirements";
import type { TaxTerm, WorkAuthorization } from "@/lib/types";

const VISAS = Object.entries(WORK_AUTHORIZATION_LABELS).filter(([value]) => value !== "other") as [WorkAuthorization, string][];

function triState(value: FormDataEntryValue | null): boolean | null {
  return value === "yes" ? true : value === "no" ? false : null;
}

function asTriState(value: boolean | null): string {
  return value === true ? "yes" : value === false ? "no" : "";
}

function Checkboxes<T extends string>({ name, legend, options, checked }: { name: string; legend: string; options: [T, string][]; checked: T[] }) {
  return (
    <fieldset className="space-y-1.5">
      <legend className="text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-1.5">
        {options.map(([value, label]) => (
          <label key={value} className="flex items-center gap-2 text-sm">
            <input type="checkbox" name={name} value={value} defaultChecked={checked.includes(value)} className="size-4 accent-primary" />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function same(a: string[], b: string[]): boolean {
  return a.length === b.length && [...a].sort().every((value, index) => value === [...b].sort()[index]);
}

/** Correct the terms and apply details. Only what changed is sent; the API then keeps those
 * fields when the posting is read again. */
export function RequirementEdit({ item, onSaved, onCancel }: { item: RequirementDetail; onSaved: (next: RequirementDetail) => void; onCancel: () => void }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const next = {
      c2c_allowed: triState(data.get("c2c_allowed")),
      tax_terms: data.getAll("tax_terms").map(String) as TaxTerm[],
      work_auth_allowed: data.getAll("work_auth_allowed").map(String) as WorkAuthorization[],
      work_auth_blocked: data.getAll("work_auth_blocked").map(String) as WorkAuthorization[],
      third_party_ok: triState(data.get("third_party_ok")),
      apply_method: String(data.get("apply_method") ?? "unknown"),
      vendor_contact_name: String(data.get("vendor_contact_name") ?? "").trim() || null,
      vendor_contact_email: String(data.get("vendor_contact_email") ?? "").trim() || null,
      end_client: String(data.get("end_client") ?? "").trim() || null,
      posting_url: String(data.get("posting_url") ?? "").trim() || null,
    };
    const body: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(next)) {
      const current = item[key as keyof RequirementDetail];
      const changed = Array.isArray(value) ? !same(value, (current as string[]) ?? []) : value !== current;
      if (changed) body[key] = value;
    }
    if (Object.keys(body).length === 0) {
      onCancel();
      return;
    }
    setPending(true);
    setError(null);
    try {
      onSaved(await api<RequirementDetail>(`/requirements/${encodeURIComponent(item.id)}`, { method: "PATCH", body }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the changes. Please try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4" aria-label="Edit terms and apply details">
      <FormAlert message={error} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field>
          <FieldLabel htmlFor="edit-c2c">Corp-to-corp</FieldLabel>
          <NativeSelect id="edit-c2c" name="c2c_allowed" defaultValue={asTriState(item.c2c_allowed)} className="w-full">
            <NativeSelectOption value="yes">C2C accepted</NativeSelectOption>
            <NativeSelectOption value="no">No C2C</NativeSelectOption>
            <NativeSelectOption value="">Not stated</NativeSelectOption>
          </NativeSelect>
        </Field>
        <Field>
          <FieldLabel htmlFor="edit-third-party">Third parties</FieldLabel>
          <NativeSelect id="edit-third-party" name="third_party_ok" defaultValue={asTriState(item.third_party_ok)} className="w-full">
            <NativeSelectOption value="yes">Accepted</NativeSelectOption>
            <NativeSelectOption value="no">No third party</NativeSelectOption>
            <NativeSelectOption value="">Not stated</NativeSelectOption>
          </NativeSelect>
        </Field>
      </div>
      <Checkboxes name="tax_terms" legend="Tax terms accepted" options={Object.entries(TAX_TERM_LABELS) as [TaxTerm, string][]} checked={item.tax_terms} />
      <Checkboxes name="work_auth_allowed" legend="Only these visas (leave empty for any)" options={VISAS} checked={item.work_auth_allowed} />
      <Checkboxes name="work_auth_blocked" legend="Visas refused" options={VISAS} checked={item.work_auth_blocked} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field>
          <FieldLabel htmlFor="edit-apply">How to apply</FieldLabel>
          <NativeSelect id="edit-apply" name="apply_method" defaultValue={item.apply_method ?? "unknown"} className="w-full">
            {Object.entries(APPLY_METHOD_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field>
          <FieldLabel htmlFor="edit-url">Posting link</FieldLabel>
          <Input id="edit-url" name="posting_url" type="url" defaultValue={item.posting_url ?? ""} maxLength={2000} />
        </Field>
        <Field>
          <FieldLabel htmlFor="edit-contact-name">Vendor contact</FieldLabel>
          <Input id="edit-contact-name" name="vendor_contact_name" defaultValue={item.vendor_contact_name ?? ""} maxLength={200} />
        </Field>
        <Field>
          <FieldLabel htmlFor="edit-contact-email">Contact email</FieldLabel>
          <Input id="edit-contact-email" name="vendor_contact_email" type="email" defaultValue={item.vendor_contact_email ?? ""} maxLength={320} />
        </Field>
        <Field>
          <FieldLabel htmlFor="edit-client">End client</FieldLabel>
          <Input id="edit-client" name="end_client" defaultValue={item.end_client ?? ""} maxLength={200} />
        </Field>
      </div>
      <div className="flex gap-2">
        <SubmitButton pending={pending} pendingLabel="Saving…">
          Save
        </SubmitButton>
        <Button type="button" variant="ghost" onClick={onCancel} disabled={pending}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
