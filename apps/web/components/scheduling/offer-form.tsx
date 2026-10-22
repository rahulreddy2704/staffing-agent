"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import type { Offer } from "@/lib/types/scheduling";

export function OfferForm({ submissionId, timezone, onCreated }: { submissionId: string; timezone: string; onCreated: (offer: Offer) => void }) {
  const [zone, setZone] = useState(timezone);
  const [slots, setSlots] = useState([""]);
  const [text, setText] = useState("");
  const [duration, setDuration] = useState(30);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [skipped, setSkipped] = useState<string[]>([]);
  const prefix = `offer-${submissionId}`;

  async function parse() {
    setPending(true); setError("");
    try {
      const parsed = await api<{ timezone: string; slots: { starts_at: string }[]; skipped: string[]; duration_minutes: number | null }>("/interview-offers/parse-slots", { method: "POST", body: { text, timezone: zone } });
      setZone(parsed.timezone); setSkipped(parsed.skipped);
      if (parsed.slots.length) setSlots(parsed.slots.slice(0, 10).map((slot) => slot.starts_at));
      if (parsed.duration_minutes) setDuration(parsed.duration_minutes);
      if (!parsed.slots.length) setError("No times were recognized. Enter times below.");
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not parse these times."); }
    finally { setPending(false); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const data = new FormData(event.currentTarget); setPending(true); setError("");
    try {
      const offer = await api<Offer>("/interview-offers", { method: "POST", body: {
        submission_id: submissionId, timezone: zone, duration_minutes: duration,
        slots: slots.map((starts_at) => ({ starts_at })), interview_type: data.get("type"), channel: data.get("channel"),
        meeting_link: data.get("meeting_link") || null, location: data.get("location") || null,
        client_contact_name: data.get("client_contact_name") || null, client_contact_email: data.get("client_contact_email") || null,
        notes: data.get("notes") || null,
      } });
      onCreated(offer);
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not send the interview invitation."); }
    finally { setPending(false); }
  }

  return <form onSubmit={submit} aria-label="Offer interview times" className="space-y-4 rounded-lg border p-4">
    {error && <p role="alert">{error}</p>}
    <div className="space-y-2"><Label htmlFor={`${prefix}-zone`}>Client timezone</Label><Input id={`${prefix}-zone`} required value={zone} onChange={(event) => setZone(event.target.value)} placeholder="America/New_York" /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-paste`}>Paste client availability (optional)</Label><textarea id={`${prefix}-paste`} className="min-h-24 w-full rounded-md border bg-background px-3 py-2 text-sm" maxLength={5000} value={text} onChange={(event) => setText(event.target.value)} /><Button type="button" variant="outline" disabled={pending || !text.trim()} onClick={() => void parse()}>Extract times</Button><p className="text-sm text-muted-foreground">Review all extracted times before sending.</p>{skipped.length > 0 && <p role="status">Not recognized: {skipped.join("; ")}</p>}</div>
    {slots.map((slot, index) => <div key={index} className="flex flex-wrap items-end gap-2"><div className="min-w-0 flex-1 space-y-2"><Label htmlFor={`${prefix}-slot-${index}`}>Time {index + 1}</Label><Input id={`${prefix}-slot-${index}`} type="datetime-local" required value={slot} onChange={(event) => setSlots(slots.map((value, i) => i === index ? event.target.value : value))} /></div>{slots.length > 1 && <Button type="button" variant="outline" disabled={pending} onClick={() => setSlots(slots.filter((_, i) => i !== index))} aria-label={`Remove time ${index + 1}`}>Remove</Button>}</div>)}
    <Button type="button" variant="outline" disabled={pending || slots.length >= 10} onClick={() => setSlots([...slots, ""])}>Add another time</Button>
    <div className="space-y-2"><Label htmlFor={`${prefix}-duration`}>Duration (minutes)</Label><Input id={`${prefix}-duration`} type="number" required min={15} max={480} value={duration} onChange={(event) => setDuration(Number(event.target.value))} /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-type`}>Interview type</Label><NativeSelect id={`${prefix}-type`} name="type"><option value="video">Video</option><option value="phone">Phone</option><option value="onsite">Onsite</option></NativeSelect></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-link`}>Meeting link (optional)</Label><Input id={`${prefix}-link`} name="meeting_link" type="url" maxLength={2000} /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-location`}>Location or phone instructions (optional)</Label><Input id={`${prefix}-location`} name="location" maxLength={500} /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-contact`}>Client contact name (optional)</Label><Input id={`${prefix}-contact`} name="client_contact_name" maxLength={120} /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-email`}>Client contact email (optional)</Label><Input id={`${prefix}-email`} name="client_contact_email" type="email" /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-notes`}>Recruiter notes (optional)</Label><textarea id={`${prefix}-notes`} name="notes" className="min-h-24 w-full rounded-md border bg-background px-3 py-2 text-sm" maxLength={1000} /></div>
    <div className="space-y-2"><Label htmlFor={`${prefix}-channel`}>Send invitation by</Label><NativeSelect id={`${prefix}-channel`} name="channel"><option value="auto">Available channel</option><option value="sms">SMS</option><option value="email">Email</option></NativeSelect></div>
    <Button disabled={pending} type="submit">{pending ? "Saving…" : "Send interview times"}</Button>
  </form>;
}
