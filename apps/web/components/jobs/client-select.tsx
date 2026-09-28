"use client";

import { Plus } from "lucide-react";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import type { Client } from "@/lib/types";

interface ClientSelectProps {
  name?: string;
  label?: string;
  clients: Client[];
  value: string;
  onChange: (clientId: string) => void;
  /** Prefills "Add client" (e.g. with the name the parse found). */
  suggestedName?: string | null;
  onCreated?: (client: Client) => void;
}

/** Pick a client, or add a new one inline. */
export function ClientSelect({ name = "client_id", label = "Client", clients, value, onChange, suggestedName, onCreated }: ClientSelectProps) {
  const selectId = useId();
  const inputId = useId();
  const [options, setOptions] = useState(clients);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState(suggestedName ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function add() {
    if (!newName.trim()) {
      setError("Enter the client's name.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const client = await api<Client>("/clients", { method: "POST", body: { name: newName.trim() } });
      setOptions((current) => [...current, client].sort((a, b) => a.name.localeCompare(b.name)));
      onChange(client.id);
      onCreated?.(client);
      setAdding(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't add the client.");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-1.5">
      <Label htmlFor={selectId}>{label}</Label>
      <div className="flex gap-2">
        <NativeSelect id={selectId} name={name} value={value} onChange={(event) => onChange(event.target.value)} className="min-w-0 flex-1">
          <NativeSelectOption value="">No client / confidential</NativeSelectOption>
          {options.map((client) => (
            <NativeSelectOption key={client.id} value={client.id}>
              {client.name}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <Button type="button" variant="outline" size="icon" aria-label="Add a new client" onClick={() => setAdding((open) => !open)}>
          <Plus aria-hidden="true" />
        </Button>
      </div>
      {adding ? (
        <div className="flex items-end gap-2 rounded-lg border p-3">
          <div className="min-w-0 flex-1 space-y-1.5">
            <Label htmlFor={inputId}>New client name</Label>
            <Input id={inputId} value={newName} onChange={(event) => setNewName(event.target.value)} maxLength={200} />
          </div>
          <Button type="button" onClick={add} disabled={pending}>
            {pending ? "Adding…" : "Add client"}
          </Button>
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
