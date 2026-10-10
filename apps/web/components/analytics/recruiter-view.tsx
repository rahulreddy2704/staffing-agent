import Link from "next/link";
import type { ReactNode } from "react";

import { None, Section } from "@/components/analytics/parts";
import { FunnelBars, RateTable, TimeToSubmitTrend, WorkDoneTable } from "@/components/analytics/shared-tables";
import { RelativeTime } from "@/components/relative-time";
import { StatTile } from "@/components/tracker/stat-tile";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CHANNEL_LABELS, JOB_STATUS_LABELS, duration, exportHref, openFor, percent, type Filters, type MyView } from "@/lib/analytics";
import { threadHref } from "@/lib/outreach";

const VIEW = "me";
const STAGE_HEADS = ["Matched", "Contacted", "Replied", "Screened", "Submitted", "Interview", "Start"];
const STAGE_KEYS = ["matched", "contacted", "replied", "screened", "submitted", "interview", "start"];

function QueueList({
  title,
  total,
  shown,
  empty,
  csv,
  children,
}: {
  title: string;
  total: number;
  shown: number;
  empty: string;
  /** The CSV of this list. */
  csv: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-2">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-medium">
          {title} <span className="text-muted-foreground tabular-nums">({total})</span>
        </h3>
        <a href={csv} download aria-label={`Export ${title} as CSV`} className="text-xs text-muted-foreground underline underline-offset-4 hover:text-foreground">
          CSV
        </a>
      </div>
      {total ? (
        <>
          <ul aria-label={title} className="divide-y rounded-lg border text-sm">
            {children}
          </ul>
          {total > shown ? <p className="text-xs text-muted-foreground">Showing {shown} of {total}.</p> : null}
        </>
      ) : (
        <p className="text-sm text-muted-foreground">{empty}</p>
      )}
    </div>
  );
}

/** One recruiter's page: their open jobs, what is waiting on them, and their own numbers. */
export function RecruiterView({ data, filters }: { data: MyView; filters: Filters }) {
  const count = (key: string) => data.funnel.find((stage) => stage.key === key)?.count ?? 0;
  const { queue } = data;
  const contacted = data.response_by_channel.reduce((sum, row) => sum + row.contacted, 0);
  const replied = data.response_by_channel.reduce((sum, row) => sum + row.replied, 0);
  const waiting = queue.submittals.total + queue.replies.total + queue.matches.total;
  const section = { filters, view: VIEW } as const;

  return (
    <div className="space-y-6">
      <section aria-label="My numbers" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatTile label="Waiting on me" value={waiting.toLocaleString("en-US")} detail={`${queue.submittals.total} submittals, ${queue.replies.total} replies, ${queue.matches.total} matches`} />
        <StatTile label="Contacted" value={count("contacted").toLocaleString("en-US")} detail={`${percent(contacted ? replied / contacted : null)} replied`} />
        <StatTile label="Screened" value={count("screened").toLocaleString("en-US")} detail="Pre-screens finished" />
        <StatTile label="Submitted" value={count("submitted").toLocaleString("en-US")} detail={`${count("interview")} interviews, ${count("start")} starts`} />
        <StatTile label="Median time to submit" value={duration(data.time_to_submit.median_seconds)} detail={`${data.time_to_submit.count} submittals`} />
        <StatTile label="Open jobs" value={data.jobs.length.toLocaleString("en-US")} detail="Draft, active or on hold" />
      </section>

      <Section title="My queue" description="Right now, whatever the dates above. The client and job filters still apply." {...section}>
        <div className="grid gap-6 lg:grid-cols-3">
          <QueueList title="Submittals waiting for approval" total={queue.submittals.total} shown={queue.submittals.items.length} empty="Nothing is waiting for your approval." csv={exportHref(filters, "queue_submittals", VIEW)}>
            {queue.submittals.items.map((item) => (
              <li key={item.id} className="flex items-baseline justify-between gap-3 px-3 py-2">
                <Link href={`/submittals?open=${item.id}`} className="min-w-0 truncate underline-offset-4 hover:underline">
                  {item.candidate}
                  <span className="text-muted-foreground"> for {item.job_title ?? "a job"}</span>
                </Link>
                <RelativeTime value={item.waiting_since} className="shrink-0 text-xs text-muted-foreground" />
              </li>
            ))}
          </QueueList>
          <QueueList title="Replies to answer" total={queue.replies.total} shown={queue.replies.items.length} empty="No candidate is waiting for a reply." csv={exportHref(filters, "queue_replies", VIEW)}>
            {queue.replies.items.map((item) => (
              <li key={item.thread_id} className="flex items-baseline justify-between gap-3 px-3 py-2">
                <Link href={threadHref(item.thread_id)} className="min-w-0 truncate underline-offset-4 hover:underline">
                  {item.candidate ?? "Unknown sender"}
                  <span className="text-muted-foreground">
                    {" "}
                    by {CHANNEL_LABELS[item.channel]?.toLowerCase() ?? item.channel}
                    {item.job_title ? ` about ${item.job_title}` : ""}
                  </span>
                </Link>
                {item.last_inbound_at ? <RelativeTime value={item.last_inbound_at} className="shrink-0 text-xs text-muted-foreground" /> : null}
              </li>
            ))}
          </QueueList>
          <QueueList title="Matches to review" total={queue.matches.total} shown={queue.matches.items.length} empty="Every ranked match has a decision." csv={exportHref(filters, "queue_matches", VIEW)}>
            {queue.matches.items.map((item) => (
              <li key={item.job_id} className="flex items-baseline justify-between gap-3 px-3 py-2">
                <Link href={`/jobs/${item.job_id}`} className="min-w-0 truncate underline-offset-4 hover:underline">
                  {item.job_title ?? "Untitled job"}
                  {item.client ? <span className="text-muted-foreground"> ({item.client})</span> : null}
                </Link>
                <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                  {item.to_review} to review, best {item.best_score}
                </span>
              </li>
            ))}
          </QueueList>
        </div>
      </Section>

      <Section title="My jobs" description="Open jobs you own, oldest first. Stage counts are candidates and jobs, all time." table="my_jobs" {...section}>
        {data.jobs.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Job</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Open for</TableHead>
                {STAGE_HEADS.map((head) => (
                  <TableHead key={head} className="text-right">
                    {head}
                  </TableHead>
                ))}
                <TableHead className="text-right">To review</TableHead>
                <TableHead className="text-right">Waiting approval</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.jobs.map((job) => (
                <TableRow key={job.id}>
                  <TableCell>
                    <Link href={`/jobs/${job.id}`} className="underline-offset-4 hover:underline">
                      {job.title ?? "Untitled job"}
                    </Link>
                    {job.client ? <span className="block text-xs text-muted-foreground">{job.client}</span> : null}
                  </TableCell>
                  <TableCell>{JOB_STATUS_LABELS[job.status] ?? job.status}</TableCell>
                  <TableCell className="text-right tabular-nums">{openFor(job.hours_open)}</TableCell>
                  {STAGE_KEYS.map((key) => (
                    <TableCell key={key} className="text-right tabular-nums">
                      {job.stages[key] ?? 0}
                    </TableCell>
                  ))}
                  <TableCell className="text-right tabular-nums">{job.matches_to_review}</TableCell>
                  <TableCell className="text-right tabular-nums">{job.pending_submittals}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <None>You don&apos;t own an open job.</None>
        )}
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Funnel" description="Candidate and job pairs on your jobs that reached each stage in the range." table="funnel" {...section}>
          <FunnelBars stages={data.funnel} />
        </Section>
        <Section title="Time to submit" description="From a job arriving to its submittal being sent. The median, week by week." table="time_to_submit" {...section}>
          <TimeToSubmitTrend data={data.time_to_submit} />
        </Section>
        <Section title="Response rate by channel" description="Of the candidates contacted about your jobs, how many wrote back on the same channel." table="response_by_channel" {...section}>
          <RateTable rows={data.response_by_channel} first="Channel" />
        </Section>
        <Section title="Work done" description="What you did in the range, from the actions logged on client jobs." table="work_done" {...section}>
          <WorkDoneTable rows={data.work_done} />
        </Section>
      </div>
    </div>
  );
}
