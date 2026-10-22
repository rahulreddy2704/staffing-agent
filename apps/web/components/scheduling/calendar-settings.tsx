"use client";

import { useState } from "react";
import { usePolled } from "@/components/outreach/use-polled";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import type { CalendarStatus, SchedulingSettings } from "@/lib/types/scheduling";

export function CalendarSettings({ canManage, callbackError, connected }: { canManage: boolean; callbackError?: string; connected: boolean }) {
  const calendar = usePolled<CalendarStatus>("/calendar", null);
  const settings = usePolled<SchedulingSettings>("/scheduling/settings", null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(callbackError || "");
  const [notice, setNotice] = useState(connected ? "Calendar connected." : "");

  async function connect(provider: "google" | "microsoft") {
    setPending(true); setError("");
    try {
      const result = await api<{ authorization_url: string }>("/calendar/connect", { method: "POST", body: { provider } });
      const url = new URL(result.authorization_url);
      if (url.protocol !== "https:") throw new Error("Invalid calendar sign-in URL.");
      window.location.assign(url.href);
    } catch (err) { setError(err instanceof Error ? err.message : "Could not connect calendar."); setPending(false); }
  }
  async function disconnect() {
    if (!window.confirm("Disconnect your calendar? Future calendar updates will stop until you reconnect.")) return;
    setPending(true); setError("");
    try { await api("/calendar/connection", { method: "DELETE" }); await calendar.reload(); setNotice("Calendar disconnected."); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Could not disconnect calendar."); }
    finally { setPending(false); }
  }

  return <div className="space-y-6" aria-busy={pending}>
    {(error || calendar.error || settings.error) && <p role="alert">{error || calendar.error || settings.error}</p>}{notice && <p role="status">{notice}</p>}
    {(calendar.error || settings.error) && <Button variant="outline" onClick={() => { void calendar.reload(); void settings.reload(); }}>Retry</Button>}
    {calendar.loading || settings.loading ? <p role="status">Loading calendar settings…</p> : <>
      {calendar.data && <section className="space-y-4 rounded-lg border p-4"><h2 className="font-semibold">Your calendar</h2>
        {calendar.data.connection ? <><p>{calendar.data.connection.provider === "google" ? "Google" : "Outlook"}: {calendar.data.connection.account_email} · {calendar.data.connection.status}</p>{calendar.data.connection.last_error && <p role="alert">{calendar.data.connection.last_error}</p>}<Button variant="outline" disabled={pending} onClick={() => void disconnect()}>Disconnect calendar</Button></> : <p>No calendar connected.</p>}
        <div className="flex flex-wrap gap-2">{calendar.data.configured.map((provider) => <Button key={provider} disabled={pending} onClick={() => void connect(provider)}>Connect {provider === "google" ? "Google" : "Outlook"}</Button>)}</div>
        {!calendar.data.configured.length && <p>Calendar sign-in is not configured for this installation. Ask your administrator to configure Google or Microsoft credentials.</p>}
      </section>}
      {settings.data && <form className="space-y-4 rounded-lg border p-4" aria-label="Scheduling defaults" onSubmit={async (event) => {
        event.preventDefault(); if (!canManage) return; const data = new FormData(event.currentTarget); setPending(true); setError(""); setNotice("");
        try {
          await api<SchedulingSettings>("/scheduling/settings", { method: "PATCH", body: {
            default_timezone: data.get("default_timezone"), link_days: Number(data.get("link_days")), candidate_cutoff_hours: Number(data.get("candidate_cutoff_hours")), no_show_flag_count: Number(data.get("no_show_flag_count")),
            reminder_24h: data.has("reminder_24h"), reminder_1h: data.has("reminder_1h"), remind_client: data.has("remind_client"),
          } }); await settings.reload(); setNotice("Scheduling defaults saved.");
        } catch (err) { setError(err instanceof ApiError ? err.message : "Could not save scheduling defaults."); }
        finally { setPending(false); }
      }}><h2 className="font-semibold">Agency scheduling defaults</h2>{!canManage && <p>Only owners and admins can change agency defaults.</p>}
        <fieldset disabled={pending || !canManage} className="space-y-4">
          <div className="space-y-2"><Label htmlFor="default-timezone">Default timezone</Label><Input id="default-timezone" name="default_timezone" required defaultValue={settings.data.default_timezone} /></div>
          {([{ key: "link_days", label: "Invitation expires after (days)", min: 1, max: 30 }, { key: "candidate_cutoff_hours", label: "Close candidate changes before interview (hours)", min: 0, max: 168 }, { key: "no_show_flag_count", label: "No-shows before ghosting risk flag", min: 1, max: 10 }] as const).map(({ key, label, min, max }) => <div key={key} className="space-y-2"><Label htmlFor={key}>{label}</Label><Input id={key} name={key} type="number" min={min} max={max} required defaultValue={settings.data![key]} /></div>)}
          {([{ key: "reminder_24h", label: "Send a reminder 24 hours before" }, { key: "reminder_1h", label: "Send a reminder 1 hour before" }, { key: "remind_client", label: "Also remind the client" }] as const).map(({ key, label }) => <label key={key} className="flex items-center gap-2"><input name={key} type="checkbox" defaultChecked={settings.data![key]} />{label}</label>)}
          {canManage && <Button type="submit">Save scheduling defaults</Button>}
        </fieldset>
      </form>}
    </>}
  </div>;
}
