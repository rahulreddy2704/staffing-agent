"use client";

import { CircleAlert } from "lucide-react";
import Link from "next/link";

import { ChannelName, MessageStatusBadge, ReplyLabelBadge } from "@/components/outreach/badges";
import { usePolled } from "@/components/outreach/use-polled";
import { RelativeTime } from "@/components/relative-time";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { REFRESH_MS, threadHref, type JobOutreachRow } from "@/lib/outreach";

/** The job's Outreach tab: everyone contacted about it, their latest message and reply. */
export function JobOutreach({ jobId }: { jobId: string }) {
  const outreach = usePolled<{ items: JobOutreachRow[] }>(`/jobs/${encodeURIComponent(jobId)}/outreach`, REFRESH_MS);

  if (outreach.error) {
    return (
      <Alert variant="destructive">
        <CircleAlert aria-hidden="true" />
        <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
          <p>{outreach.error}</p>
          <Button size="sm" variant="outline" onClick={() => outreach.reload()}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  if (outreach.data === null) {
    return (
      <div className="space-y-2" aria-busy="true">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
        <p role="status" className="sr-only">
          Loading who was contacted…
        </p>
      </div>
    );
  }
  const rows = outreach.data.items;
  if (rows.length === 0) {
    return (
      <p className="rounded-xl border border-dashed px-6 py-12 text-center text-sm text-muted-foreground">
        Nobody has been contacted about this job yet. Use Contact top matches on the Matches tab, or Contact now on a match.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      <p className="text-sm text-muted-foreground">
        {rows.length === 1 ? "1 candidate" : `${rows.length} candidates`} contacted. Replies show up here within a minute.
      </p>
      <Table aria-label="Candidates contacted">
        <TableHeader>
          <TableRow>
            <TableHead>Candidate</TableHead>
            <TableHead>Channel</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Reply</TableHead>
            <TableHead>Last activity</TableHead>
            <TableHead>
              <span className="sr-only">Conversation</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={`${row.candidate.id}-${row.thread_id}`}>
              <TableCell>
                <Link href={`/candidates/${row.candidate.id}`} prefetch={false} className="font-medium underline-offset-4 hover:underline">
                  {row.candidate.full_name}
                </Link>
              </TableCell>
              <TableCell className="text-muted-foreground">
                <ChannelName channel={row.channel} />
              </TableCell>
              <TableCell>
                <MessageStatusBadge status={row.status} blockReason={row.block_reason} />
              </TableCell>
              <TableCell>
                <span className="flex items-center gap-2">
                  {row.label ? <ReplyLabelBadge label={row.label} /> : null}
                  <span className="text-muted-foreground">{row.replies === 0 ? "No reply yet" : row.replies === 1 ? "1 reply" : `${row.replies} replies`}</span>
                </span>
              </TableCell>
              <TableCell className="text-muted-foreground">
                <RelativeTime value={row.last_message_at} />
              </TableCell>
              <TableCell className="text-right">
                <Link href={threadHref(row.thread_id)} className="text-sm font-medium underline-offset-4 hover:underline" aria-label={`Open the conversation with ${row.candidate.full_name}`}>
                  Open
                </Link>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
