"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import { usePolled } from "@/components/outreach/use-polled";

interface Provider { provider: "bullhorn" | "ceipal" | "jobdiva"; label: string; secret_label: string }
interface Connection { id: string; provider: Provider["provider"]; status: string; last_run_at: string | null; last_error: string | null }
interface Run { id: string; started_at: string; pulled_count: number; error_count: number }

export function AtsConnections({ canManage }: { canManage: boolean }) {
  const providers = usePolled<{ providers: Provider[] }>("/ats/catalog", null);
  const connections = usePolled<{ items: Connection[] }>("/ats/connections", 30_000);
  const [runsFor, setRunsFor] = useState("");
  const runs = usePolled<{ items: Run[] }>(runsFor ? `/ats/connections/${runsFor}/runs` : null, null);
  const [provider, setProvider] = useState<Provider["provider"]>("bullhorn");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  async function act(path: string, method: "POST" | "DELETE", body?: object) {
    setBusy(true); setError(""); setNotice("");
    try { await api(path, { method, body }); await connections.reload(); setNotice("Saved."); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Could not update the ATS connection."); }
    finally { setBusy(false); }
  }
  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); const element = event.currentTarget; const form = new FormData(element);
    const providerToCreate = available.some((item) => item.provider === provider) ? provider : available[0]?.provider;
    if (!providerToCreate) return;
    const config = providerToCreate === "bullhorn"
      ? { auth_url: String(form.get("auth_url") || ""), client_id: String(form.get("client_id") || "") }
      : { base_url: String(form.get("base_url") || "") };
    setBusy(true); setError(""); setNotice("");
    try {
      await api("/ats/connections", { method: "POST", body: { provider: providerToCreate, config, secret: form.get("secret") || null } });
      element.reset(); await connections.reload(); setNotice("Connection saved.");
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not save the ATS connection."); }
    finally { setBusy(false); }
  }
  const available = providers.data?.providers.filter((item) => !connections.data?.items.some((existing) => existing.provider === item.provider)) ?? [];
  const selectedProvider = available.some((item) => item.provider === provider) ? provider : available[0]?.provider;
  return <section className="space-y-6" aria-busy={busy}>
    {(error || providers.error || connections.error || runs.error) && <p role="alert">{error || providers.error || connections.error || runs.error}</p>}{notice && <p role="status">{notice}</p>}
    {canManage && available.length > 0 && <form className="space-y-4 rounded-lg border p-4" aria-label="Add ATS connection" onSubmit={create}>
      <h2 className="font-semibold">Add ATS connection</h2>
      <div className="space-y-2"><Label htmlFor="provider">Provider</Label><select id="provider" className="h-10 w-full rounded-md border bg-background px-3" value={selectedProvider} onChange={(e) => setProvider(e.target.value as Provider["provider"])}>{available.map((item) => <option key={item.provider} value={item.provider}>{item.label}</option>)}</select></div>
      {selectedProvider === "bullhorn" ? <><div className="space-y-2"><Label htmlFor="auth_url">Bullhorn auth URL</Label><Input id="auth_url" name="auth_url" type="url" /></div><div className="space-y-2"><Label htmlFor="client_id">Client ID</Label><Input id="client_id" name="client_id" /></div></> : <div className="space-y-2"><Label htmlFor="base_url">{selectedProvider === "ceipal" ? "Ceipal" : "JobDiva"} base URL</Label><Input id="base_url" name="base_url" type="url" /></div>}
      <div className="space-y-2"><Label htmlFor="secret">Credentials</Label><Input id="secret" name="secret" type="password" autoComplete="new-password" /><p className="text-sm text-muted-foreground">Encrypted at rest; credentials are not displayed after saving.</p></div>
      <Button disabled={busy}>Save connection</Button>
    </form>}
    {connections.loading && <p role="status">Loading connections…</p>}{connections.data?.items.length === 0 && <p>No ATS connections yet.</p>}
    <ul className="space-y-4">{connections.data?.items.map((conn) => <li key={conn.id} className="space-y-3 rounded-lg border p-4"><h2 className="font-semibold">{conn.provider} · {conn.status}</h2>{conn.last_run_at && <p>Last sync: {new Date(conn.last_run_at).toLocaleString()}</p>}{conn.last_error && <p role="alert">{conn.last_error}</p>}<div className="flex flex-wrap gap-2"><Button variant="outline" disabled={busy} onClick={() => void act(`/ats/connections/${conn.id}/test`, "POST")}>Test connection</Button><Button disabled={busy} onClick={() => void act(`/ats/connections/${conn.id}/run`, "POST")}>Sync now</Button><Button variant="outline" onClick={() => setRunsFor(runsFor === conn.id ? "" : conn.id)}>Sync history</Button>{canManage && <Button variant="destructive" disabled={busy} onClick={() => { if (window.confirm("Remove this ATS connection and its external record links? Imported records remain.")) void act(`/ats/connections/${conn.id}`, "DELETE"); }}>Remove</Button>}</div>{runsFor === conn.id && runs.data && <ul aria-label="Sync history">{runs.data.items.map((run) => <li key={run.id}>{new Date(run.started_at).toLocaleString()} · {run.pulled_count} records · {run.error_count} errors</li>)}</ul>}</li>)}</ul>
    <p className="text-sm text-muted-foreground">Live Bullhorn, Ceipal and JobDiva transports are not implemented. A saved live connection cannot sync until provider support is available; test adapters use fixture records.</p>
  </section>;
}
