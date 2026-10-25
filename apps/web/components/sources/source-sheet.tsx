"use client";

import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton, TextField } from "@/components/form";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import {
  SCHEDULE_OPTIONS,
  catalogEntry,
  configFromForm,
  defaultConfig,
  type CatalogAdapter,
  type CatalogField,
  type ConfigValue,
  type Source,
  type SourceInput,
} from "@/lib/sources";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

const keyOf = (entry: CatalogAdapter) => `${entry.adapter}:${entry.provider}`;

interface SourceSheetProps {
  catalog: CatalogAdapter[];
  /** All the agency's sources, so a free source can name the paid one to fall back to. */
  sources: Source[];
  source: Source | "new" | null;
  onClose: () => void;
  onSaved: () => Promise<void> | void;
}

interface FallbackChoice {
  id: string;
  name: string;
}

function ConfigField({ field, value, fallbackChoices }: { field: CatalogField; value: ConfigValue; fallbackChoices: FallbackChoice[] }) {
  const id = `source-config-${field.name}`;
  const name = `config.${field.name}`;
  if (field.name === "fallback_source_id") {
    // A free source hands over to one paid source when a site refuses it (see the sources README).
    return (
      <Field>
        <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
        <NativeSelect id={id} name={name} className="w-full" defaultValue={typeof value === "string" ? value : ""}>
          <NativeSelectOption value="">No paid source (just wait for the next run)</NativeSelectOption>
          {fallbackChoices.map((choice) => (
            <NativeSelectOption key={choice.id} value={choice.id}>
              {choice.name}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        {field.help ? <FieldDescription>{field.help}</FieldDescription> : null}
      </Field>
    );
  }
  if (field.kind === "boolean") {
    const hintId = field.help ? `${id}-help` : undefined;
    return (
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <input id={id} name={name} type="checkbox" defaultChecked={Boolean(value)} aria-describedby={hintId} className="size-4" />
          <label htmlFor={id} className="text-sm">
            {field.label}
          </label>
        </div>
        {field.help ? (
          <p id={hintId} className="pl-6 text-sm text-muted-foreground">
            {field.help}
          </p>
        ) : null}
      </div>
    );
  }
  if (field.kind === "list") {
    const hintId = field.help ? `${id}-help` : undefined;
    return (
      <Field>
        <FieldLabel htmlFor={id}>{field.label}</FieldLabel>
        <textarea
          id={id}
          name={name}
          rows={4}
          required={field.required}
          aria-describedby={hintId}
          defaultValue={Array.isArray(value) ? value.join("\n") : ""}
          className={TEXTAREA}
        />
        {field.help ? <FieldDescription id={hintId}>{field.help}</FieldDescription> : null}
      </Field>
    );
  }
  return (
    <TextField
      id={id}
      name={name}
      label={field.label}
      description={field.help ?? undefined}
      type={field.kind === "number" ? "number" : "text"}
      min={field.minimum ?? undefined}
      max={field.maximum ?? undefined}
      required={field.required}
      defaultValue={value === null || value === undefined ? "" : String(value)}
    />
  );
}

export function SourceSheet({ catalog, sources, source, onClose, onSaved }: SourceSheetProps) {
  const [kind, setKind] = useState(catalog[0] ? keyOf(catalog[0]) : "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isNew = source === "new";
  const entry = isNew ? catalog.find((item) => keyOf(item) === kind) : source ? catalogEntry(catalog, source) : undefined;
  const values = isNew ? (entry ? defaultConfig(entry) : {}) : (source?.config ?? {});
  const schedule = isNew || !source ? 120 : source.schedule_minutes;
  // Paid sources only: a free source can't fall back to another free one, and a source can't name itself.
  const fallbackChoices = sources
    .filter((item) => item.adapter !== "public_site" && item.id !== (source && source !== "new" ? source.id : null))
    .map((item) => ({ id: item.id, name: item.name }));
  const schedules = SCHEDULE_OPTIONS.some((option) => option.minutes === schedule)
    ? SCHEDULE_OPTIONS
    : [...SCHEDULE_OPTIONS, { minutes: schedule, label: `Every ${schedule} minutes` }];

  function close() {
    setError(null);
    onClose();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!entry || !source) return;
    const data = new FormData(event.currentTarget);
    const body: SourceInput = {
      name: String(data.get("name") ?? "").trim(),
      config: configFromForm(entry, data),
      schedule_minutes: Number(data.get("schedule_minutes")),
      enabled: data.get("enabled") === "on",
    };
    const secret = String(data.get("secret") ?? "").trim();
    if (secret) body.secret = secret;
    setPending(true);
    setError(null);
    try {
      if (isNew) {
        await api("/sources", { method: "POST", body: { ...body, adapter: entry.adapter, provider: entry.provider } });
      } else {
        await api(`/sources/${encodeURIComponent(source.id)}`, { method: "PATCH", body });
      }
      await onSaved();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the source. Please try again.");
    } finally {
      setPending(false);
    }
  }

  const title = isNew ? "Add a requirement source" : `Edit ${source?.name ?? "source"}`;
  const secretHint = isNew
    ? "Stored encrypted and never shown again."
    : source && typeof source !== "string" && source.has_secret
      ? "Saved. Leave empty to keep it."
      : "Not set yet. The source can't run without it.";

  return (
    <Sheet open={source !== null} onOpenChange={(open) => (open ? null : close())}>
      <SheetContent className="overflow-y-auto">
        <form key={`${isNew ? kind : (source?.id ?? "")}`} onSubmit={submit} className="flex h-full flex-col" aria-label={title}>
          <SheetHeader>
            <SheetTitle>{title}</SheetTitle>
            <SheetDescription>
              {entry?.adapter === "dice"
                ? "Dice has no licensed feed, so this uses a scraper on Apify. Dice's terms forbid scraping; turning it on is the agency's call."
                : entry?.adapter === "email_inbox"
                  ? "Reads the shared inbox where vendors send requirements. Nothing in the mailbox is changed."
                  : entry?.adapter === "public_site"
                    ? "Reads public job listings the site allows us to read. Free: no account. If the site refuses us, the paid source below runs instead."
                    : "Searches a licensed jobs feed. Each search costs provider credits, so keep the list short."}
            </SheetDescription>
          </SheetHeader>
          <div className="space-y-4 px-4">
            {isNew ? (
              <Field>
                <FieldLabel htmlFor="source-kind">Type</FieldLabel>
                <NativeSelect id="source-kind" className="w-full" value={kind} onChange={(event) => setKind(event.target.value)}>
                  {catalog.map((item) => (
                    <NativeSelectOption key={keyOf(item)} value={keyOf(item)}>
                      {item.label}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </Field>
            ) : null}
            <TextField
              id="source-name"
              name="name"
              label="Name"
              required
              maxLength={100}
              defaultValue={isNew ? (entry?.label.split(" (")[0] ?? "") : (source?.name ?? "")}
            />
            {entry?.fields.map((field) => (
              <ConfigField
                key={field.name}
                field={field}
                value={values[field.name] ?? null}
                fallbackChoices={fallbackChoices}
              />
            ))}
            {/* A source that needs no secret (public listings) shows no secret field. */}
            {entry?.secret_label === "" ? null : (
              <TextField
                id="source-secret"
                name="secret"
                label={entry?.secret_label ?? "Password or API key"}
                type="password"
                autoComplete="new-password"
                maxLength={2000}
                description={secretHint}
              />
            )}
            <Field>
              <FieldLabel htmlFor="source-schedule">How often</FieldLabel>
              <NativeSelect id="source-schedule" name="schedule_minutes" className="w-full" defaultValue={String(schedule)}>
                {schedules.map((option) => (
                  <NativeSelectOption key={option.minutes} value={String(option.minutes)}>
                    {option.label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </Field>
            <div className="flex items-center gap-2">
              <input
                id="source-enabled"
                name="enabled"
                type="checkbox"
                defaultChecked={isNew ? true : Boolean(source && source.enabled)}
                className="size-4"
              />
              <label htmlFor="source-enabled" className="text-sm">
                On (runs on its schedule)
              </label>
            </div>
            <FormAlert message={error} />
          </div>
          <SheetFooter>
            <SubmitButton pending={pending} pendingLabel="Saving…">
              {isNew ? "Add source" : "Save changes"}
            </SubmitButton>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  );
}
