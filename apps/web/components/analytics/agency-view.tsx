import { CircleAlert, Download } from "lucide-react";
import Link from "next/link";

import { None, Section } from "@/components/analytics/parts";
import { FunnelBars, RateTable, TimeToSubmitTrend, WorkDoneTable } from "@/components/analytics/shared-tables";
import { StatTile } from "@/components/tracker/stat-tile";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { JOB_STATUS_LABELS, duration, exportHref, openFor, pageHref, percent, shortDay, type AgencyDashboard, type Filters } from "@/lib/analytics";

const VIEW = "agency";

/** The owner's and admins' page: where time goes, who submits, which jobs are stuck. */
export function AgencyView({ data, filters }: { data: AgencyDashboard; filters: Filters }) {
  const count = (key: string) => data.funnel.find((stage) => stage.key === key)?.count ?? 0;
  const contacted = data.response_by_channel.reduce((sum, row) => sum + row.contacted, 0);
  const replied = data.response_by_channel.reduce((sum, row) => sum + row.replied, 0);
  const tts = data.time_to_submit;
  const stuck = data.jobs_without_submittal;
  const section = { filters, view: VIEW } as const;

  return (
    <div className="space-y-6">
      <section aria-label="Headline numbers" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Matched" value={count("matched").toLocaleString("en-US")} detail="Candidate and job pairs" />
        <StatTile label="Contacted" value={count("contacted").toLocaleString("en-US")} detail={`${percent(contacted ? replied / contacted : null)} replied`} />
        <StatTile label="Submitted" value={count("submitted").toLocaleString("en-US")} detail={`${count("interview")} interviews, ${count("start")} starts`} />
        <StatTile
          label="Median time to submit"
          value={duration(tts.median_seconds)}
          detail={tts.count ? `${tts.count} sent with a clock, ${tts.within_30_minutes} within 30 minutes` : "No submittals yet"}
        />
        <StatTile label="Slowest to submit" value={duration(tts.slowest_seconds)} detail={tts.fastest_seconds !== null ? `Fastest ${duration(tts.fastest_seconds)}` : undefined} />
        <StatTile label="Jobs with no submittal" value={stuck.total.toLocaleString("en-US")} detail="Open for over 24 hours" />
      </section>

      <section
        aria-labelledby="stuck-title"
        className={stuck.total ? "rounded-xl border border-amber-600/40 bg-amber-500/5 p-4" : "rounded-xl border p-4"}
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 id="stuck-title" className="flex items-center gap-2 text-sm font-semibold">
              {stuck.total ? <CircleAlert className="size-4 text-amber-700 dark:text-amber-400" aria-hidden="true" /> : null}
              {stuck.total ? `Alert: ${stuck.total} ${stuck.total === 1 ? "job has" : "jobs have"} no submittal after 24 hours` : "No job is waiting on a first submittal"}
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">Right now, whatever the dates above: draft and active jobs received over 24 hours ago with nothing sent to the client.</p>
          </div>
          <Button asChild variant="outline" size="sm">
            <a href={exportHref(filters, "jobs_without_submittal", VIEW)} download aria-label="Export jobs with no submittal as CSV">
              <Download aria-hidden="true" />
              CSV
            </a>
          </Button>
        </div>
        {stuck.items.length ? (
          <Table className="mt-3">
            <TableHeader>
              <TableRow>
                <TableHead>Job</TableHead>
                <TableHead>Client</TableHead>
                <TableHead>Recruiter</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Open for</TableHead>
                <TableHead className="text-right">Waiting approval</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {stuck.items.map((job) => (
                <TableRow key={job.id}>
                  <TableCell>
                    <Link href={`/jobs/${job.id}`} className="underline-offset-4 hover:underline">
                      {job.title ?? "Untitled job"}
                    </Link>
                  </TableCell>
                  <TableCell>{job.client ?? "—"}</TableCell>
                  <TableCell>{job.owner ?? "Unassigned"}</TableCell>
                  <TableCell>{JOB_STATUS_LABELS[job.status] ?? job.status}</TableCell>
                  <TableCell className="text-right tabular-nums">{openFor(job.hours_open)}</TableCell>
                  <TableCell className="text-right tabular-nums">{job.pending_submittals}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : null}
        {stuck.total > stuck.items.length ? <p className="mt-2 text-xs text-muted-foreground">Showing the {stuck.items.length} oldest of {stuck.total}.</p> : null}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Funnel" description="Candidate and job pairs with an event in the range, stage by stage." table="funnel" {...section}>
          <FunnelBars stages={data.funnel} />
        </Section>

        <Section title="Time to submit" description="From a job arriving to its submittal being sent. The median, week by week." table="time_to_submit" {...section}>
          <TimeToSubmitTrend data={tts} />
        </Section>

        <Section
          title="Submittals per recruiter per week"
          description="Submittals sent in the range, each counted when it went out, under the recruiter who owns the job (whoever made it when the job has no owner). Weeks start on Monday (UTC)."
          table="submittals_by_recruiter"
          className="lg:col-span-2"
          {...section}
        >
          {data.submittals_by_recruiter.rows.length ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Recruiter</TableHead>
                  {data.submittals_by_recruiter.weeks.map((week) => (
                    <TableHead key={week} className="text-right">
                      {shortDay(week)}
                    </TableHead>
                  ))}
                  <TableHead className="text-right">Total</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.submittals_by_recruiter.rows.map((row) => (
                  <TableRow key={row.id ?? "none"}>
                    <TableCell>
                      {row.id ? (
                        <Link href={pageHref(filters, { view: "me", recruiter: row.id })} className="underline-offset-4 hover:underline">
                          {row.name}
                        </Link>
                      ) : (
                        row.name
                      )}
                    </TableCell>
                    {row.weeks.map((n, index) => (
                      <TableCell key={data.submittals_by_recruiter.weeks[index]} className="text-right tabular-nums">
                        {n}
                      </TableCell>
                    ))}
                    <TableCell className="text-right font-medium tabular-nums">{row.total}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <None />
          )}
        </Section>

        <Section title="Response rate by channel" description="Of the candidates contacted about a job, how many wrote back on the same channel." table="response_by_channel" {...section}>
          <RateTable rows={data.response_by_channel} first="Channel" />
        </Section>

        <Section title="Response rate by template" description="The same, by the message template that was sent." table="response_by_template" {...section}>
          <RateTable rows={data.response_by_template} first="Template" />
        </Section>

        <Section
          title="Work done"
          description="What each person did in the range, from the actions logged on client jobs."
          table="work_done"
          className="lg:col-span-2"
          {...section}
        >
          <WorkDoneTable rows={data.work_done} />
        </Section>
      </div>
    </div>
  );
}
