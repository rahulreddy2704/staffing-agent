"use client";

import { CircleAlert, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { BenchStatusBadge } from "@/components/bench/bench-filters";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";
import {
  BENCH_STATUS_LABELS,
  TAX_TERM_LABELS,
  daysOnBenchLabel,
  targetRate,
  visaWarning,
  type BenchAction,
  type BenchActionResult,
  type BenchConsultant,
} from "@/lib/bench";
import { formatLocation, workAuthorizationLabel } from "@/lib/candidates";
import type { BenchStatus, User } from "@/lib/types";

function where(item: BenchConsultant): string {
  const place = formatLocation({ ...item, country: null });
  const parts = [item.remote_only ? "Remote only" : place, item.relocation_ok ? "Will relocate" : null];
  return parts.filter(Boolean).join(" · ") || "—";
}

function resultMessage(result: BenchActionResult): string {
  const parts = [`${result.updated} updated`];
  if (result.unchanged) parts.push(`${result.unchanged} unchanged`);
  return parts.join(", ");
}

export function BenchTable({ items, team }: { items: BenchConsultant[]; team: User[] }) {
  const router = useRouter();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [status, setStatus] = useState<BenchStatus | "">("");
  const [owner, setOwner] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  const allSelected = items.length > 0 && items.every((item) => selected.has(item.id));
  function toggle(id: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function run(action: BenchAction, extra: Record<string, unknown> = {}) {
    setBusy(true);
    setMessage(null);
    try {
      const result = await api<BenchActionResult>("/bench/actions", {
        method: "POST",
        body: { candidate_ids: [...selected], action, ...extra },
      });
      setMessage({ tone: "ok", text: resultMessage(result) });
      setSelected(new Set());
      router.refresh();
    } catch (error) {
      setMessage({ tone: "error", text: error instanceof ApiError ? error.message : "Something went wrong. Please try again." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      {selected.size > 0 ? (
        <div role="region" aria-label="Bulk actions" className="flex flex-wrap items-end gap-3 rounded-lg border bg-muted/40 p-3">
          <p className="text-sm font-medium">{selected.size} selected</p>
          <div className="flex items-end gap-2">
            <div className="space-y-1">
              <Label htmlFor="bulk-status">Bench status</Label>
              <NativeSelect id="bulk-status" size="sm" value={status} onChange={(event) => setStatus(event.target.value as BenchStatus | "")}>
                <NativeSelectOption value="">Choose…</NativeSelectOption>
                {Object.entries(BENCH_STATUS_LABELS).map(([value, label]) => (
                  <NativeSelectOption key={value} value={value}>
                    {label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <Button size="sm" variant="outline" disabled={busy || !status} onClick={() => run("set_status", { bench_status: status })}>
              Set status
            </Button>
          </div>
          <div className="flex items-end gap-2">
            <div className="space-y-1">
              <Label htmlFor="bulk-owner">Owner</Label>
              <NativeSelect id="bulk-owner" size="sm" value={owner} onChange={(event) => setOwner(event.target.value)}>
                <NativeSelectOption value="">Choose…</NativeSelectOption>
                <NativeSelectOption value="none">Unassigned</NativeSelectOption>
                {team.map((user) => (
                  <NativeSelectOption key={user.id} value={user.id}>
                    {user.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <Button size="sm" variant="outline" disabled={busy || !owner} onClick={() => run("assign_owner", { marketing_owner_user_id: owner === "none" ? null : owner })}>
              Assign
            </Button>
          </div>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => run("remove")}>
            Remove from bench
          </Button>
          {busy ? <LoaderCircle className="size-4 animate-spin" aria-label="Working" /> : null}
        </div>
      ) : null}
      {message ? (
        message.tone === "error" ? (
          <Alert variant="destructive">
            <CircleAlert aria-hidden="true" />
            <AlertDescription>
              <p>{message.text}</p>
            </AlertDescription>
          </Alert>
        ) : (
          <p role="status" className="text-sm text-muted-foreground">
            {message.text}
          </p>
        )
      ) : null}

      <Table aria-label="Bench">
        <TableHeader>
          <TableRow>
            <TableHead className="w-8">
              <input
                type="checkbox"
                aria-label="Select all"
                checked={allSelected}
                onChange={() => setSelected(allSelected ? new Set() : new Set(items.map((item) => item.id)))}
                className="size-4 accent-primary"
              />
            </TableHead>
            <TableHead>Consultant</TableHead>
            <TableHead>Visa</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="text-right">Days on bench</TableHead>
            <TableHead>Target rate</TableHead>
            <TableHead>Terms</TableHead>
            <TableHead>Owner</TableHead>
            <TableHead>Location</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {items.map((item) => {
            const warning = visaWarning(item.visa_expiry);
            return (
              <TableRow key={item.id} data-state={selected.has(item.id) ? "selected" : undefined}>
                <TableCell>
                  <input
                    type="checkbox"
                    aria-label={`Select ${item.full_name}`}
                    checked={selected.has(item.id)}
                    onChange={() => toggle(item.id)}
                    className="size-4 accent-primary"
                  />
                </TableCell>
                <TableCell className="max-w-56">
                  <Link prefetch={false} href={`/candidates/${item.id}`} className="font-medium underline-offset-4 hover:underline">
                    {item.full_name}
                  </Link>
                  <p className="truncate text-xs text-muted-foreground">{item.title ?? "No title"}</p>
                </TableCell>
                <TableCell>
                  {workAuthorizationLabel(item.work_authorization) ?? <span className="text-muted-foreground">Not on file</span>}
                  {warning ? (
                    <Badge variant="outline" className="mt-1 block w-fit border-amber-600/40 font-normal text-amber-800 dark:text-amber-300">
                      {warning}
                    </Badge>
                  ) : null}
                </TableCell>
                <TableCell>
                  <BenchStatusBadge status={item.bench_status} />
                </TableCell>
                <TableCell className="text-right tabular-nums">{daysOnBenchLabel(item.days_on_bench)}</TableCell>
                <TableCell className="whitespace-nowrap">{targetRate(item) ?? <span className="text-muted-foreground">—</span>}</TableCell>
                <TableCell>{item.tax_terms_ok.length ? item.tax_terms_ok.map((term) => TAX_TERM_LABELS[term]).join(", ") : <span className="text-muted-foreground">—</span>}</TableCell>
                <TableCell>{item.marketing_owner?.name ?? <span className="text-muted-foreground">Unassigned</span>}</TableCell>
                <TableCell className="max-w-44 truncate">{where(item)}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
