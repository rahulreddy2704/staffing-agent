"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { usePolled } from "@/components/outreach/use-polled";
import { api, ApiError } from "@/lib/api";

interface Campaign { id: string; name: string; months: number; batch_size: number; channel_mode: string; status: string }
interface Preview { candidate_id: string; full_name: string; channel: string; body: string; send_after: string | null; fit_jobs: { job_id: string; title: string; score: number }[] }
interface Detail extends Campaign { recipients: { full_name: string; channel: string; status: string; response: string | null; fit_jobs: { title: string; score: number }[] }[]; placements: number }

export function ReactivationView() {
  const campaigns = usePolled<Campaign[]>("/reactivation/campaigns", 60_000);
  const [selected, setSelected] = useState("");
  const preview = usePolled<Preview[]>(selected ? `/reactivation/campaigns/${selected}/preview` : null, null);
  const detail = usePolled<Detail>(selected ? `/reactivation/campaigns/${selected}` : null, 30_000);
  const [checked, setChecked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    try {
      const result = await api<Campaign>("/reactivation/campaigns", { method: "POST", body: { name: form.get("name"), months: Number(form.get("months")), batch_size: Number(form.get("batch_size")), channel_mode: form.get("channel_mode") } });
      setSelected(result.id); await campaigns.reload(); setNotice("Campaign created. Review eligible candidates before sending.");
      formElement.reset();
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not create campaign."); }
    finally { setBusy(false); }
  }

  async function send() {
    if (!selected || checked.length === 0 || !window.confirm(`Queue messages for ${checked.length} selected candidates?`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ queued: number }>(`/reactivation/campaigns/${selected}/send`, { method: "POST", body: { candidate_ids: checked } });
      setNotice(`${result.queued} messages queued. Delivery still checks consent and opt-outs.`); setChecked([]);
      await Promise.all([campaigns.reload(), preview.reload(), detail.reload()]);
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not queue messages."); }
    finally { setBusy(false); }
  }

  return <div className="space-y-8" aria-busy={busy}>
    {(error || campaigns.error || preview.error || detail.error) && <p role="alert">{error || campaigns.error || preview.error || detail.error}</p>}
    {notice && <p role="status">{notice}</p>}
    <form className="grid gap-4 rounded-lg border p-4 sm:grid-cols-2" aria-label="Create reactivation campaign" onSubmit={create}>
      <div className="space-y-2"><Label htmlFor="campaign-name">Campaign name</Label><Input id="campaign-name" name="name" maxLength={120} required /></div>
      <div className="space-y-2"><Label htmlFor="months">Not contacted for (months)</Label><Input id="months" name="months" type="number" min={1} max={60} defaultValue={6} required /></div>
      <div className="space-y-2"><Label htmlFor="batch-size">Maximum candidates</Label><Input id="batch-size" name="batch_size" type="number" min={1} max={50} defaultValue={20} required /></div>
      <div className="space-y-2"><Label htmlFor="channel-mode">Message channel</Label><select id="channel-mode" name="channel_mode" className="h-10 w-full rounded-md border bg-background px-3"><option value="auto">Use an eligible channel</option><option value="sms">Text</option><option value="email">Email</option></select></div>
      <div className="sm:col-span-2"><Button disabled={busy}>Create campaign</Button></div>
    </form>
    <section className="space-y-3"><h2 className="text-lg font-semibold">Campaigns</h2>
      {campaigns.loading && <p role="status">Loading campaigns…</p>}
      {campaigns.data?.length === 0 && <p>No campaigns yet.</p>}
      <ul className="space-y-2">{campaigns.data?.map((row) => <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3"><span><strong>{row.name}</strong> · {row.months} months · {row.status}</span><Button variant={selected === row.id ? "default" : "outline"} onClick={() => { setSelected(row.id); setChecked([]); }}>Review</Button></li>)}</ul>
    </section>
    {selected && <section className="space-y-4"><h2 className="text-lg font-semibold">Eligible candidates</h2>
      {preview.loading && <p role="status">Checking eligibility and consent…</p>}
      {preview.data?.length === 0 && <p>No eligible candidates have a matching active role, current consent and an available contact channel.</p>}
      <ul className="space-y-3">{preview.data?.map((person) => <li key={person.candidate_id} className="rounded-lg border p-4">
        <label className="flex gap-3 font-medium"><input type="checkbox" checked={checked.includes(person.candidate_id)} onChange={(event) => setChecked((old) => event.target.checked ? [...old, person.candidate_id] : old.filter((id) => id !== person.candidate_id))} />{person.full_name} · {person.channel}</label>
        <p className="mt-2 text-sm">{person.body}</p><ul className="mt-2 text-sm text-muted-foreground">{person.fit_jobs.map((job) => <li key={job.job_id}>{job.title} · match {job.score}</li>)}</ul>
      </li>)}</ul>
      <Button disabled={busy || checked.length === 0} onClick={() => void send()}>Queue selected ({checked.length})</Button>
      {detail.data && <div className="space-y-3"><h3 className="font-semibold">Campaign results · {detail.data.placements} placements attributed</h3><ul className="space-y-2">{detail.data.recipients.map((recipient, index) => <li key={`${recipient.full_name}-${index}`} className="rounded-lg border p-3">{recipient.full_name} · {recipient.channel} · {recipient.status} · {recipient.response ?? "No response yet"}</li>)}</ul></div>}
    </section>}
  </div>;
}
