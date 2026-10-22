"use client";

import Link from "next/link";
import { useState } from "react";
import { usePolled } from "@/components/outreach/use-polled";
import { OfferForm } from "@/components/scheduling/offer-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import type { Interview, NeedsScheduling, SchedulingSettings } from "@/lib/types/scheduling";

const reasons = { no_times: "No times offered", awaiting_candidate: "Awaiting candidate", other_times_requested: "Other times requested", offer_expired: "Offer expired", link_not_sent: "Invitation not sent" };

export function InterviewsView() {
  const [view, setView] = useState<"upcoming" | "past" | "needs">("upcoming");
  const [offset, setOffset] = useState(0);
  const [offering, setOffering] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const interviews = usePolled<{ items: Interview[]; total: number }>(view === "needs" ? null : `/interviews?view=${view}&limit=50&offset=${offset}`, 60_000);
  const needs = usePolled<{ items: NeedsScheduling[] }>(view === "needs" ? "/interviews/needs-scheduling" : null, 60_000);
  const settings = usePolled<SchedulingSettings>("/scheduling/settings", null);

  async function act(path: string, body?: object) {
    setPending(true); setError(""); setNotice("");
    try {
      const result = await api<{ link?: { sent: boolean; block_text: string | null } }>(path, { method: "POST", body });
      setNotice(result.link && !result.link.sent ? result.link.block_text || "Invitation saved but not sent. Check outreach settings." : "Saved.");
      setEditing(null); await Promise.all([interviews.reload(), needs.reload()]);
    } catch (err) { setError(err instanceof ApiError ? err.message : "Could not update the interview."); }
    finally { setPending(false); }
  }

  const date = (value: string, zone: string) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: zone }).format(new Date(value));
  return <section className="space-y-5" aria-busy={pending}>
    <div className="flex flex-wrap gap-2" role="group" aria-label="Interview views">{(["upcoming", "needs", "past"] as const).map((item) => <Button key={item} variant={view === item ? "default" : "outline"} aria-pressed={view === item} onClick={() => { setView(item); setOffset(0); }}>{item === "needs" ? "Needs scheduling" : item === "past" ? "Past interviews" : "Upcoming"}</Button>)}<Button variant="outline" disabled={pending} onClick={() => { void interviews.reload(); void needs.reload(); }}>Refresh</Button><Link href="/settings/calendar" className="self-center underline">Calendar settings</Link></div>
    {(error || interviews.error || needs.error || settings.error) && <p role="alert">{error || interviews.error || needs.error || settings.error}</p>}
    {notice && <p role="status">{notice}</p>}
    {(interviews.loading || needs.loading) && <p role="status">Loading interviews…</p>}
    {view === "needs" ? <ul className="space-y-4" aria-label="Needs scheduling">
      {needs.data?.items.length === 0 && <li>No submissions need scheduling.</li>}
      {needs.data?.items.map((item) => <li key={item.submission_id} className="space-y-3 rounded-lg border p-4">
        <h2 className="font-semibold">{item.candidate.full_name} · {item.job.title ?? "Untitled job"}</h2><p>{reasons[item.reason]}</p>
        {item.offer && <><p>{item.offer.other_times_note}</p>{item.offer.link.block_text && <p>{item.offer.link.block_text}</p>}<ul>{item.offer.slots.map((slot) => <li key={slot.id}>{date(slot.starts_at, item.offer!.timezone)} · {item.offer!.timezone} · {slot.available ? "Available" : "Unavailable"}</li>)}</ul></>}
        <div className="flex flex-wrap gap-2"><Button disabled={pending || !settings.data} onClick={() => setOffering(offering === item.submission_id ? null : item.submission_id)}>{offering === item.submission_id ? "Close offer form" : "Offer times"}</Button>{item.offer?.status === "open" && <><Button variant="outline" disabled={pending} onClick={() => void act(`/interview-offers/${item.offer!.id}/resend`)}>Resend invitation</Button><Button variant="destructive" disabled={pending} onClick={() => { if (window.confirm("Cancel this invitation?")) void act(`/interview-offers/${item.offer!.id}/cancel`); }}>Cancel invitation</Button></>}</div>
        {offering === item.submission_id && settings.data && <OfferForm submissionId={item.submission_id} timezone={settings.data.default_timezone} onCreated={(offer) => { setOffering(null); setNotice(offer.link.sent ? "Interview times sent." : offer.link.block_text || "Times saved but invitation was not sent."); void needs.reload(); }} />}
      </li>)}
    </ul> : <>
      <ul className="space-y-4" aria-label="Interviews">{interviews.data?.items.length === 0 && <li>No interviews in this view.</li>}{interviews.data?.items.map((item) => <li key={item.id} className="space-y-3 rounded-lg border p-4">
        <h2 className="font-semibold"><Link href={`/candidates/${item.candidate.id}`} className="underline">{item.candidate.full_name}</Link> · <Link href={`/jobs/${item.job.id}`} className="underline">{item.job.title ?? "Untitled job"}</Link></h2>
        <p>{date(item.starts_at, item.timezone)} · {item.timezone} · {item.interview_type}</p><p>Status: {item.status.replaceAll("_", " ")}</p>
        {item.location && <p>{item.location}</p>}{item.meeting_link && /^https?:\/\//i.test(item.meeting_link) && <a className="underline" href={item.meeting_link} target="_blank" rel="noreferrer">Open meeting</a>}
        {item.calendar_error && <p role="alert">Calendar update failed: {item.calendar_error}</p>}{!item.calendar_synced && !item.calendar_error && item.status === "scheduled" && <p>Calendar update pending.</p>}
        {item.candidate_stats.ghosting && <p>Ghosting risk: {item.candidate_stats.no_shows} candidate no-shows.</p>}
        {item.status === "scheduled" && <div className="flex flex-wrap gap-2">
          <Button variant="outline" disabled={pending} onClick={() => setEditing(editing === item.id ? null : item.id)}>Change interview</Button>
          {item.awaiting_outcome && <>{([['completed', 'Mark completed'], ['candidate_no_show', 'Candidate no-show'], ['client_no_show', 'Client no-show']] as const).map(([outcome, label]) => <Button key={outcome} variant="outline" disabled={pending} onClick={() => void act(`/interviews/${item.id}/outcome`, { outcome })}>{label}</Button>)}</>}
        </div>}
        {editing === item.id && item.status === "scheduled" && <div className="space-y-4">
          <form className="space-y-2" aria-label="Reschedule interview" onSubmit={(event) => { event.preventDefault(); const data = new FormData(event.currentTarget); void act(`/interviews/${item.id}/reschedule`, { starts_at: data.get("starts_at"), timezone: data.get("timezone") }); }}>
            <Label htmlFor={`time-${item.id}`}>New date and time</Label><Input id={`time-${item.id}`} name="starts_at" type="datetime-local" required /><Label htmlFor={`zone-${item.id}`}>Timezone</Label><Input id={`zone-${item.id}`} name="timezone" defaultValue={item.timezone} required /><Button disabled={pending}>Save new time</Button>
          </form>
          <form className="space-y-2" aria-label="Cancel interview" onSubmit={(event) => { event.preventDefault(); const data = new FormData(event.currentTarget); if (window.confirm("Cancel this interview and notify the parties?")) void act(`/interviews/${item.id}/cancel`, { reason: data.get("reason") || null, reoffer: data.has("reoffer") }); }}>
            <Label htmlFor={`reason-${item.id}`}>Cancellation reason (optional)</Label><Input id={`reason-${item.id}`} name="reason" maxLength={500} /><label className="flex items-center gap-2"><input type="checkbox" name="reoffer" defaultChecked />Make this time available again</label><Button variant="destructive" disabled={pending}>Cancel interview</Button>
          </form>
        </div>}
      </li>)}</ul>
      {interviews.data && <div className="flex items-center gap-3"><Button variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</Button><span>{interviews.data.total} interviews</span><Button variant="outline" disabled={offset + 50 >= interviews.data.total} onClick={() => setOffset(offset + 50)}>Next</Button></div>}
    </>}
  </section>;
}
