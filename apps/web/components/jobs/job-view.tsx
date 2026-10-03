"use client";

import { CircleAlert, LoaderCircle, Mail, Pencil, RotateCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, type KeyboardEvent, type ReactNode } from "react";

import { SkillChips } from "@/components/candidates/badges";
import { JobStatusBadge, PriorityBadge } from "@/components/jobs/badges";
import { JobForm } from "@/components/jobs/job-form";
import { MatchesPanel } from "@/components/matching/matches-panel";
import { JobOutreach } from "@/components/outreach/job-outreach";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { WORK_AUTHORIZATION_LABELS } from "@/lib/candidates";
import { formatDateTime } from "@/lib/format";
import { EMPLOYMENT_LABELS, NEXT_STATUSES, billRate, jobLocation, jobTitle, payRange } from "@/lib/jobs";
import type { Client, JobDetail, JobStatus, User } from "@/lib/types";
import { cn } from "@/lib/utils";

const POLL_MS = 2000;
const TABS = [
  { id: "overview", label: "Overview" },
  { id: "matches", label: "Matches" },
  { id: "outreach", label: "Outreach" },
  { id: "screenings", label: "Screenings", later: "AI pre-screens arrive with the pre-screen step." },
  { id: "submittals", label: "Submittals", later: "Submittal packs arrive with the submittal step." },
] as const;
type TabId = (typeof TABS)[number]["id"];

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-3 sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-sm [overflow-wrap:anywhere] sm:col-span-2">{children}</dd>
    </div>
  );
}

const NONE = <span className="text-muted-foreground">Not specified</span>;

function Requirements({ job }: { job: JobDetail }) {
  const auth = job.work_auth_allowed.map((value) => WORK_AUTHORIZATION_LABELS[value] ?? value).join(", ");
  return (
    <dl className="divide-y">
      <Row label="Must-have skills">
        {job.must_have_skills.length ? <SkillChips skills={job.must_have_skills} /> : <span className="text-destructive">None yet</span>}
      </Row>
      <Row label="Nice to have">{job.nice_to_have_skills.length ? <SkillChips skills={job.nice_to_have_skills} /> : NONE}</Row>
      <Row label="Experience">{job.min_years_experience ? `${Number(job.min_years_experience)}+ years` : NONE}</Row>
      <Row label="Location">{jobLocation(job)}</Row>
      <Row label="Employment">
        {[job.employment_type ? EMPLOYMENT_LABELS[job.employment_type] : null, job.duration_text].filter(Boolean).join(" · ") || NONE}
      </Row>
      <Row label="Pay rate">{payRange(job) ?? NONE}</Row>
      <Row label="Bill rate">{billRate(job) ?? NONE}</Row>
      <Row label="Work authorization">{auth ? `${auth} only` : "Not restricted"}</Row>
      <Row label="Corp-to-corp">{job.c2c_allowed === null ? NONE : job.c2c_allowed ? "Allowed" : "Not allowed (W2 only)"}</Row>
      <Row label="Openings">{job.openings}</Row>
      <Row label="Start date">{job.start_date ?? NONE}</Row>
      <Row label="Interview process">{job.interview_process ?? NONE}</Row>
    </dl>
  );
}

export function JobView({ initial, clients, team, timeline }: { initial: JobDetail; clients: Client[]; team: User[]; timeline: ReactNode }) {
  const router = useRouter();
  const [job, setJob] = useState(initial);
  const [tab, setTab] = useState<TabId>("overview");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const parsing = job.parse_status === "queued";

  useEffect(() => {
    if (!parsing) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await api<JobDetail>(`/jobs/${encodeURIComponent(job.id)}`);
        setJob(next);
        if (next.parse_status !== "queued") router.refresh();
      } catch {
        // Try again on the next tick.
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [parsing, job.id, router]);

  async function act(label: string, run: () => Promise<JobDetail>) {
    setBusy(label);
    setError(null);
    try {
      setJob(await run());
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  const post = (path: string) => () => api<JobDetail>(`/jobs/${encodeURIComponent(job.id)}${path}`, { method: "POST" });
  const setStatus = (status: JobStatus) => () =>
    api<JobDetail>(`/jobs/${encodeURIComponent(job.id)}`, { method: "PATCH", body: { status } });

  async function addSuggestedClient() {
    await act("client", async () => {
      const client = await api<Client>("/clients", { method: "POST", body: { name: job.suggested_client_name } });
      return api<JobDetail>(`/jobs/${encodeURIComponent(job.id)}`, { method: "PATCH", body: { client_id: client.id } });
    });
  }

  function onTabKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const index = TABS.findIndex((t) => t.id === tab);
    const next = TABS[(index + (event.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
    setTab(next.id);
    document.getElementById(`job-tab-${next.id}`)?.focus();
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 space-y-1">
          <p className="text-sm font-medium text-muted-foreground">{job.client?.name ?? "No client"}</p>
          <h1 className="text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]">{jobTitle(job)}</h1>
          <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <JobStatusBadge status={job.status} />
            <PriorityBadge priority={job.priority} />
            <span>{jobLocation(job)}</span>
            <span>· Received {formatDateTime(job.received_at)}</span>
            <span>· {job.owner?.name ?? "Unassigned"}</span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {job.status === "draft" ? (
            <Button onClick={() => act("activate", post("/activate"))} disabled={busy !== null || job.activation_problems.length > 0}>
              {busy === "activate" ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
              Activate job
            </Button>
          ) : null}
          {NEXT_STATUSES[job.status].map((next) => (
            <Button key={next.status} variant="outline" onClick={() => act(next.status, setStatus(next.status))} disabled={busy !== null}>
              {next.label}
            </Button>
          ))}
        </div>
      </div>

      {error ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{error}</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {parsing ? (
        <Alert>
          <LoaderCircle className="animate-spin" aria-hidden="true" />
          <AlertDescription>
            <p role="status">Reading the job order… This usually takes a few seconds.</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {job.parse_status === "failed" ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
            <p>{job.parse_error ?? "The job order couldn't be read."}</p>
            <Button size="sm" variant="outline" onClick={() => act("reparse", post("/reparse"))} disabled={busy !== null}>
              <RotateCw aria-hidden="true" />
              Read again
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
      {job.status === "draft" && !parsing && job.activation_problems.length > 0 ? (
        <div className="rounded-lg border border-dashed p-3 text-sm" role="note">
          <p className="font-medium">Before this job can be activated:</p>
          <ul className="mt-1 list-disc pl-5 text-muted-foreground">
            {job.activation_problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {job.suggested_client_name && !job.client ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-sm">
          <p>
            The job order names <span className="font-medium">{job.suggested_client_name}</span>, which isn&apos;t one of your clients yet.
          </p>
          <Button size="sm" variant="outline" onClick={addSuggestedClient} disabled={busy !== null}>
            Add as a client
          </Button>
        </div>
      ) : null}

      <div role="tablist" aria-label="Job sections" className="flex gap-1 overflow-x-auto border-b" onKeyDown={onTabKey}>
        {TABS.map((item) => (
          <button
            key={item.id}
            id={`job-tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            aria-controls={`job-panel-${item.id}`}
            tabIndex={tab === item.id ? 0 : -1}
            onClick={() => setTab(item.id)}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              tab === item.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
          </button>
        ))}
      </div>

      {TABS.map((item) => (
        <div key={item.id} id={`job-panel-${item.id}`} role="tabpanel" aria-labelledby={`job-tab-${item.id}`} hidden={tab !== item.id}>
          {item.id === "matches" ? (
            tab === "matches" ? <MatchesPanel jobId={job.id} jobStatus={job.status} /> : null
          ) : item.id === "outreach" ? (
            tab === "outreach" ? <JobOutreach jobId={job.id} /> : null
          ) : "later" in item ? (
            <p className="rounded-xl border border-dashed px-6 py-12 text-center text-sm text-muted-foreground">{item.later}</p>
          ) : (
            <div className="grid items-start gap-6 lg:grid-cols-5">
              <Card className="lg:col-span-3">
                <CardHeader>
                  <CardTitle>
                    <h2>Requirements</h2>
                  </CardTitle>
                  {!editing && !parsing ? (
                    <CardAction>
                      <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                        <Pencil aria-hidden="true" />
                        Edit
                      </Button>
                    </CardAction>
                  ) : null}
                </CardHeader>
                <CardContent>
                  {editing ? (
                    <JobForm
                      job={job}
                      clients={clients}
                      team={team}
                      submitLabel="Save changes"
                      onCancel={() => setEditing(false)}
                      onSubmit={async (body) => {
                        const saved = await api<JobDetail>(`/jobs/${encodeURIComponent(job.id)}`, { method: "PATCH", body });
                        setJob(saved);
                        setEditing(false);
                        router.refresh();
                      }}
                    />
                  ) : (
                    <Requirements job={job} />
                  )}
                </CardContent>
              </Card>
              <div className="space-y-6 lg:col-span-2">
                {job.intake_email ? (
                  <Card>
                    <CardHeader>
                      <CardTitle className="flex items-center gap-2">
                        <Mail className="size-4" aria-hidden="true" />
                        <h2>Received by email</h2>
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="gap-1 text-sm">
                      <p className="font-medium [overflow-wrap:anywhere]">{job.intake_email.subject ?? "(no subject)"}</p>
                      <p className="text-muted-foreground [overflow-wrap:anywhere]">
                        From {job.intake_email.from_name ? `${job.intake_email.from_name} <${job.intake_email.from_email}>` : job.intake_email.from_email}
                      </p>
                      <p className="text-muted-foreground">{formatDateTime(job.intake_email.received_at)}</p>
                      {job.intake_email.attachment_names.length ? (
                        <p className="text-muted-foreground">Attachments: {job.intake_email.attachment_names.join(", ")}</p>
                      ) : null}
                    </CardContent>
                  </Card>
                ) : null}
                <Card>
                  <CardHeader>
                    <CardTitle>
                      <h2>Activity</h2>
                    </CardTitle>
                  </CardHeader>
                  <CardContent>{timeline}</CardContent>
                </Card>
                {job.description_raw ? (
                  <details className="rounded-xl border bg-card p-4 text-sm">
                    <summary className="cursor-pointer font-medium">Original job order</summary>
                    <pre className="mt-3 max-h-96 overflow-auto font-sans whitespace-pre-wrap text-muted-foreground">{job.description_raw}</pre>
                  </details>
                ) : null}
              </div>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
