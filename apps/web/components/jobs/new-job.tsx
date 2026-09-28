"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent, type KeyboardEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { ClientSelect } from "@/components/jobs/client-select";
import { JobForm } from "@/components/jobs/job-form";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import { PRIORITY_LABELS } from "@/lib/jobs";
import type { Client, JobDetail, User } from "@/lib/types";
import { cn } from "@/lib/utils";

const TABS = [
  { id: "paste", label: "Paste a job description" },
  { id: "form", label: "Fill in a form" },
] as const;
type TabId = (typeof TABS)[number]["id"];

function PasteForm({ clients }: { clients: Client[] }) {
  const router = useRouter();
  const [clientId, setClientId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = String(data.get("text") ?? "").trim();
    if (text.length < 30) {
      setError("Paste the full job description (at least a few lines).");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const job = await api<JobDetail>("/jobs/intake/paste", {
        method: "POST",
        body: { text, client_id: clientId || null, priority: String(data.get("priority") ?? "normal") },
      });
      router.push(`/jobs/${job.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the job order. Please try again.");
      setPending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      <Field>
        <FieldLabel htmlFor="paste-text">Job description</FieldLabel>
        <textarea
          id="paste-text"
          name="text"
          rows={14}
          maxLength={60000}
          placeholder="Paste the job description, the client's email or the VMS requisition…"
          className="w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        />
        <FieldDescription>AI reads the title, must-have and nice-to-have skills, location, rates and work authorization. You review everything before activating.</FieldDescription>
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <ClientSelect clients={clients} value={clientId} onChange={setClientId} label="Client (optional)" />
        <div className="space-y-1.5">
          <FieldLabel htmlFor="paste-priority">Priority</FieldLabel>
          <NativeSelect id="paste-priority" name="priority" defaultValue="normal" className="w-full">
            {Object.entries(PRIORITY_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
      </div>
      <FormAlert message={error} />
      <SubmitButton pending={pending} pendingLabel="Saving…">
        Read job order
      </SubmitButton>
    </form>
  );
}

/** Paste a job description (AI reads it) or type the job in. */
export function NewJob({ clients, team }: { clients: Client[]; team: User[] }) {
  const router = useRouter();
  const [tab, setTab] = useState<TabId>("paste");

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const next = tab === "paste" ? "form" : "paste";
    setTab(next);
    document.getElementById(`new-job-tab-${next}`)?.focus();
  }

  return (
    <div className="space-y-5">
      <div role="tablist" aria-label="How to add the job order" className="inline-flex rounded-lg bg-muted p-1" onKeyDown={onKeyDown}>
        {TABS.map((item) => (
          <button
            key={item.id}
            id={`new-job-tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            aria-controls={`new-job-panel-${item.id}`}
            tabIndex={tab === item.id ? 0 : -1}
            onClick={() => setTab(item.id)}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              tab === item.id ? "bg-background shadow-xs" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
          </button>
        ))}
      </div>
      <div id="new-job-panel-paste" role="tabpanel" aria-labelledby="new-job-tab-paste" hidden={tab !== "paste"}>
        <PasteForm clients={clients} />
      </div>
      <div id="new-job-panel-form" role="tabpanel" aria-labelledby="new-job-tab-form" hidden={tab !== "form"}>
        <JobForm
          clients={clients}
          team={team}
          submitLabel="Save job order"
          onSubmit={async (body) => {
            const job = await api<JobDetail>("/jobs", { method: "POST", body });
            router.push(`/jobs/${job.id}`);
          }}
        />
      </div>
    </div>
  );
}
