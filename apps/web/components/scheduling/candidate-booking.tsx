"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import { API_PREFIX } from "@/lib/constants";
import type { PublicSchedule } from "@/lib/types/scheduling";

export function CandidateBooking({ token }: { token: string }) {
  const path = `/schedule/${encodeURIComponent(token)}`;
  const [schedule, setSchedule] = useState<PublicSchedule | null>(null);
  const [zone, setZone] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    api<PublicSchedule>(path, { signal: controller.signal }).then((data) => {
      setSchedule(data);
      setZone(Intl.DateTimeFormat().resolvedOptions().timeZone || data.timezone);
      setError("");
    }).catch((err: unknown) => { if (!controller.signal.aborted) setError(err instanceof ApiError ? err.message : "Could not load your interview. Please try again."); });
    return () => controller.abort();
  }, [path, attempt]);

  async function act(action: string, body: object) {
    setPending(true); setError("");
    try { setSchedule(await api<PublicSchedule>(`${path}/${action}`, { method: "POST", body })); setNote(""); }
    catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save your choice. Please try again.");
      if (err instanceof ApiError && err.status === 409) {
        try { setSchedule(await api<PublicSchedule>(path)); }
        catch { setError("Your choice could not be saved and available times could not be refreshed. Reload this page before trying again."); }
      }
    } finally { setPending(false); }
  }

  let validZone = true;
  try { new Intl.DateTimeFormat("en", { timeZone: zone || "UTC" }); } catch { validZone = false; }
  const date = (value: string) => new Intl.DateTimeFormat(undefined, { dateStyle: "full", timeStyle: "short", timeZone: validZone ? zone || "UTC" : schedule?.timezone }).format(new Date(value));

  return <section className="space-y-5" aria-busy={pending}>
    <h1 className="text-2xl font-semibold">Your interview</h1>
    {error && <div role="alert" className="space-y-2"><p>{error}</p><Button variant="outline" onClick={() => setAttempt(attempt + 1)} disabled={pending}>Reload available times</Button></div>}
    {!schedule ? !error && <p role="status">Loading interview…</p> : <>
      <p>Hi {schedule.candidate_first_name}. {schedule.agency_name} invites you to interview for <strong>{schedule.job_title}</strong>.</p>
      <p>{schedule.duration_minutes} minutes · {schedule.interview_type}</p>
      <div className="space-y-2"><Label htmlFor="display-zone">Display timezone</Label><Input id="display-zone" value={zone} onChange={(event) => setZone(event.target.value)} aria-invalid={!validZone} aria-describedby="timezone-help" /><p id="timezone-help" className="text-sm text-muted-foreground">{validZone ? `Times shown in ${zone}.` : `Enter an IANA timezone, such as America/New_York. Showing ${schedule.timezone} until corrected.`}</p></div>
      {schedule.status === "expired" || schedule.status === "cancelled" ? <p role="status">This invitation is {schedule.status}. Please contact your recruiter for new times.</p> : <>
        {schedule.booking && <div className="space-y-3 rounded-lg border p-4">
          <h2 className="font-semibold">Interview confirmed</h2><p>{date(schedule.booking.starts_at)}</p>
          {schedule.booking.location && <p>{schedule.booking.location}</p>}
          {schedule.booking.meeting_link && /^https?:\/\//i.test(schedule.booking.meeting_link) && <a className="underline" href={schedule.booking.meeting_link} rel="noreferrer">Join interview</a>}
          <p><a className="underline" href={`${API_PREFIX}${path}/calendar.ics`}>Download calendar invite</a></p>
          {!schedule.booking.can_change && <p>Changes are closed. Please contact your recruiter.</p>}
        </div>}
        {(!schedule.booking || schedule.booking.can_change) && <>
          <h2 className="font-semibold">{schedule.booking ? "Choose a new time" : "Choose an interview time"}</h2>
          <div className="grid gap-3" role="group" aria-label="Available times">
            {schedule.slots.map((slot) => <Button key={slot.id} className="h-auto min-h-11 whitespace-normal py-3" variant="outline" disabled={pending || !validZone} onClick={() => void act(schedule.booking ? "reschedule" : "book", { slot_id: slot.id })}>{date(slot.starts_at)}</Button>)}
            {schedule.slots.length === 0 && <p>No times are currently available. Ask your recruiter for other times below.</p>}
          </div>
          <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void act("other-times", { note: note.trim() || null }); }}>
            <Label htmlFor="candidate-note">Availability or cancellation reason (optional)</Label><textarea id="candidate-note" className="min-h-24 w-full rounded-md border bg-background px-3 py-2 text-sm" value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />
            <p className="text-sm text-muted-foreground">Your note is shared with your recruiter to arrange this interview.</p>
            <div className="flex flex-wrap gap-2"><Button type="submit" variant="outline" disabled={pending}>Request other times</Button>{schedule.booking && <Button type="button" variant="destructive" disabled={pending} onClick={() => { if (window.confirm("Cancel your confirmed interview?")) void act("cancel", { reason: note.trim() || null }); }}>Cancel interview</Button>}</div>
          </form>
          {schedule.other_times_requested && <p role="status">Your recruiter has been asked for other times.</p>}
          <p className="text-sm text-muted-foreground">You can change or cancel until {schedule.cutoff_hours} hours before the interview.</p>
        </>}
      </>}
    </>}
  </section>;
}
