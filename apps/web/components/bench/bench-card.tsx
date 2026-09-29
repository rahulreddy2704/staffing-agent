"use client";

import { Armchair, Pencil } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";

import { BenchStatusBadge } from "@/components/bench/bench-filters";
import { FormAlert, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import { BENCH_STATUS_LABELS, TAX_TERM_LABELS, daysOnBenchLabel, targetRate, visaWarning } from "@/lib/bench";
import { WORK_AUTHORIZATION_LABELS, workAuthorizationLabel } from "@/lib/candidates";
import type { BenchStatus, Candidate, CandidateUpdateRequest, TaxTerm, User } from "@/lib/types";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-3 sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-sm [overflow-wrap:anywhere] sm:col-span-2">{children}</dd>
    </div>
  );
}

const DASH = <span className="text-muted-foreground">—</span>;

function text(data: FormData, name: string): string | null {
  const value = String(data.get(name) ?? "").trim();
  return value === "" ? null : value;
}

function sameNumber(a: string | null, b: string | null): boolean {
  return (a === null ? null : Number(a)) === (b === null ? null : Number(b));
}

/** Only what changed, so the API logs and locks just those fields. */
function changes(candidate: Candidate, data: FormData): CandidateUpdateRequest {
  const next: CandidateUpdateRequest = {};
  const status = String(data.get("bench_status")) as BenchStatus;
  if (status !== candidate.bench_status) next.bench_status = status;
  const since = text(data, "bench_since");
  if (since && since !== candidate.bench_since) next.bench_since = since;
  const auth = text(data, "work_authorization") as Candidate["work_authorization"];
  if (auth !== candidate.work_authorization) next.work_authorization = auth;
  const expiry = text(data, "visa_expiry");
  if (expiry !== candidate.visa_expiry) next.visa_expiry = expiry;
  const low = text(data, "target_rate_min");
  const high = text(data, "target_rate_max");
  const unit = low || high ? (String(data.get("target_rate_unit")) as Candidate["target_rate_unit"]) : null;
  if (!sameNumber(low, candidate.target_rate_min) || !sameNumber(high, candidate.target_rate_max) || unit !== candidate.target_rate_unit) {
    Object.assign(next, { target_rate_min: low, target_rate_max: high, target_rate_unit: unit });
  }
  const terms = data.getAll("tax_terms_ok").map(String) as TaxTerm[];
  if ([...terms].sort().join() !== [...candidate.tax_terms_ok].sort().join()) next.tax_terms_ok = terms;
  const relocation = String(data.get("relocation_ok"));
  const relocationValue = relocation === "" ? null : relocation === "yes";
  if (relocationValue !== candidate.relocation_ok) next.relocation_ok = relocationValue;
  const places = String(data.get("preferred_locations") ?? "")
    .split(/[\n;]/)
    .map((place) => place.trim())
    .filter(Boolean);
  if (places.join("|") !== candidate.preferred_locations.join("|")) next.preferred_locations = places;
  const remote = data.get("remote_only") === "on";
  if (remote !== candidate.remote_only) next.remote_only = remote;
  const owner = text(data, "marketing_owner_user_id");
  if (owner !== (candidate.marketing_owner?.id ?? null)) next.marketing_owner_user_id = owner;
  return next;
}

/** Bench Sales details on a candidate's profile: join or leave the bench, and edit what's needed to market them. */
export function BenchCard({ initial, team }: { initial: Candidate; team: User[] }) {
  const router = useRouter();
  const [candidate, setCandidate] = useState(initial);
  const [editing, setEditing] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(body: CandidateUpdateRequest) {
    setPending(true);
    setError(null);
    try {
      const saved = await api<Candidate>(`/candidates/${encodeURIComponent(candidate.id)}`, { method: "PATCH", body });
      setCandidate(saved);
      setEditing(false);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setPending(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = changes(candidate, new FormData(event.currentTarget));
    if (Object.keys(body).length === 0) setEditing(false);
    else void save(body);
  }

  const warning = visaWarning(candidate.visa_expiry);
  return (
    <section aria-labelledby="bench-title">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Armchair className="size-4" aria-hidden="true" />
            <h2 id="bench-title">Bench</h2>
          </CardTitle>
          <CardDescription>
            {candidate.is_bench ? "Marketed to C2C requirements by your bench sales team." : "Not on the bench."}
          </CardDescription>
          {candidate.is_bench && !editing ? (
            <CardAction>
              <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                <Pencil aria-hidden="true" />
                Edit
              </Button>
            </CardAction>
          ) : null}
        </CardHeader>
        <CardContent className="space-y-4">
          <FormAlert message={error} />
          {!candidate.is_bench ? (
            <Button onClick={() => save({ is_bench: true })} disabled={pending}>
              Add to bench
            </Button>
          ) : editing ? (
            <form onSubmit={submit} aria-label="Edit bench details" className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="bench-status">Bench status</Label>
                  <NativeSelect id="bench-status" name="bench_status" defaultValue={candidate.bench_status ?? "on_bench"} className="w-full">
                    {Object.entries(BENCH_STATUS_LABELS).map(([value, label]) => (
                      <NativeSelectOption key={value} value={value}>
                        {label}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="bench-since">On bench since</Label>
                  <Input id="bench-since" name="bench_since" type="date" defaultValue={candidate.bench_since ?? ""} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="bench-visa">Visa</Label>
                  <NativeSelect id="bench-visa" name="work_authorization" defaultValue={candidate.work_authorization ?? ""} className="w-full">
                    <NativeSelectOption value="">Not on file</NativeSelectOption>
                    {Object.entries(WORK_AUTHORIZATION_LABELS).map(([value, label]) => (
                      <NativeSelectOption key={value} value={value}>
                        {label}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="bench-visa-expiry">Visa expiry</Label>
                  <Input id="bench-visa-expiry" name="visa_expiry" type="date" defaultValue={candidate.visa_expiry ?? ""} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="bench-rate-min">Target rate from</Label>
                  <Input id="bench-rate-min" name="target_rate_min" type="number" min={0} step={0.01} defaultValue={candidate.target_rate_min ?? ""} />
                </div>
                <div className="grid grid-cols-[1fr_auto] gap-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="bench-rate-max">Target rate to</Label>
                    <Input id="bench-rate-max" name="target_rate_max" type="number" min={0} step={0.01} defaultValue={candidate.target_rate_max ?? ""} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="bench-rate-unit">Per</Label>
                    <NativeSelect id="bench-rate-unit" name="target_rate_unit" defaultValue={candidate.target_rate_unit ?? "hour"}>
                      <NativeSelectOption value="hour">Hour</NativeSelectOption>
                      <NativeSelectOption value="year">Year</NativeSelectOption>
                    </NativeSelect>
                  </div>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="bench-owner">Marketing owner</Label>
                  <NativeSelect id="bench-owner" name="marketing_owner_user_id" defaultValue={candidate.marketing_owner?.id ?? ""} className="w-full">
                    <NativeSelectOption value="">Unassigned</NativeSelectOption>
                    {team.map((user) => (
                      <NativeSelectOption key={user.id} value={user.id}>
                        {user.name}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="bench-relocation">Relocation</Label>
                  <NativeSelect
                    id="bench-relocation"
                    name="relocation_ok"
                    defaultValue={candidate.relocation_ok === null ? "" : candidate.relocation_ok ? "yes" : "no"}
                    className="w-full"
                  >
                    <NativeSelectOption value="">Not known</NativeSelectOption>
                    <NativeSelectOption value="yes">Open to relocating</NativeSelectOption>
                    <NativeSelectOption value="no">Not relocating</NativeSelectOption>
                  </NativeSelect>
                </div>
                <div className="space-y-1.5 sm:col-span-2">
                  <Label htmlFor="bench-places">Preferred locations</Label>
                  <Input id="bench-places" name="preferred_locations" defaultValue={candidate.preferred_locations.join("; ")} placeholder="Dallas, TX; Austin, TX" />
                  <p className="text-xs text-muted-foreground">Separate with semicolons.</p>
                </div>
              </div>
              <fieldset className="flex flex-wrap items-center gap-4 text-sm">
                <legend className="mb-2 text-sm font-medium">Accepts</legend>
                {Object.entries(TAX_TERM_LABELS).map(([value, label]) => (
                  <label key={value} className="flex items-center gap-2">
                    <input type="checkbox" name="tax_terms_ok" value={value} defaultChecked={candidate.tax_terms_ok.includes(value as TaxTerm)} className="size-4 accent-primary" />
                    {label}
                  </label>
                ))}
                <label className="flex items-center gap-2">
                  <input type="checkbox" name="remote_only" defaultChecked={candidate.remote_only} className="size-4 accent-primary" />
                  Remote only
                </label>
              </fieldset>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex gap-2">
                  <SubmitButton pending={pending} pendingLabel="Saving…">
                    Save bench details
                  </SubmitButton>
                  <Button type="button" variant="ghost" onClick={() => setEditing(false)} disabled={pending}>
                    Cancel
                  </Button>
                </div>
                <Button type="button" variant="ghost" onClick={() => save({ is_bench: false })} disabled={pending}>
                  Remove from bench
                </Button>
              </div>
            </form>
          ) : (
            <dl className="divide-y">
              <Row label="Status">{candidate.bench_status ? <BenchStatusBadge status={candidate.bench_status} /> : DASH}</Row>
              <Row label="Days on bench">
                {daysOnBenchLabel(candidate.days_on_bench)}
                {candidate.bench_since ? <span className="text-muted-foreground"> (since {candidate.bench_since})</span> : null}
              </Row>
              <Row label="Visa">
                {workAuthorizationLabel(candidate.work_authorization) ?? "Not on file"}
                {candidate.visa_expiry ? <span className="text-muted-foreground"> · expires {candidate.visa_expiry}</span> : null}
                {warning ? <p className="text-amber-700 dark:text-amber-300">{warning}</p> : null}
              </Row>
              <Row label="Target rate">{targetRate(candidate) ?? DASH}</Row>
              <Row label="Accepts">{candidate.tax_terms_ok.length ? candidate.tax_terms_ok.map((term) => TAX_TERM_LABELS[term]).join(", ") : DASH}</Row>
              <Row label="Marketing owner">{candidate.marketing_owner?.name ?? "Unassigned"}</Row>
              <Row label="Location">
                {[
                  candidate.remote_only ? "Remote only" : null,
                  candidate.relocation_ok === null ? null : candidate.relocation_ok ? "Open to relocating" : "Not relocating",
                  candidate.preferred_locations.length ? `Prefers ${candidate.preferred_locations.join("; ")}` : null,
                ]
                  .filter(Boolean)
                  .join(" · ") || DASH}
              </Row>
            </dl>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
