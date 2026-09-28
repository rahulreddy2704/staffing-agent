import { Search } from "lucide-react";
import Link from "next/link";

import { SkillChips } from "@/components/candidates/badges";
import { JobStatusBadge, ParseBadge, PriorityBadge } from "@/components/jobs/badges";
import { RelativeTime } from "@/components/relative-time";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  JOB_PAGE_SIZE,
  JOB_STATUS_LABELS,
  PRIORITY_LABELS,
  hasJobFilters,
  jobLocation,
  jobTitle,
  jobsHref,
  type JobFilters,
} from "@/lib/jobs";
import type { JobListItem } from "@/lib/types";

/** A plain GET form: the URL holds the filters. */
export function JobFiltersForm({ filters }: { filters: JobFilters }) {
  return (
    <form method="get" action="/jobs" role="search" aria-label="Search jobs" className="flex flex-col gap-3 lg:flex-row lg:items-end">
      <div className="relative min-w-0 flex-1">
        <Label htmlFor="job-q" className="sr-only">
          Keywords
        </Label>
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input id="job-q" name="q" type="search" defaultValue={filters.q} placeholder="Title, skill, client or location" maxLength={200} className="pl-8" />
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:flex">
        <div className="space-y-1.5">
          <Label htmlFor="job-status">Status</Label>
          <NativeSelect id="job-status" name="status" defaultValue={filters.status} className="w-full lg:w-36">
            <NativeSelectOption value="">Open</NativeSelectOption>
            {Object.entries(JOB_STATUS_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
            <NativeSelectOption value="all">All</NativeSelectOption>
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="job-priority">Priority</Label>
          <NativeSelect id="job-priority" name="priority" defaultValue={filters.priority} className="w-full lg:w-32">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(PRIORITY_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="job-owner">Owner</Label>
          <NativeSelect id="job-owner" name="owner" defaultValue={filters.owner} className="w-full lg:w-36">
            <NativeSelectOption value="">Anyone</NativeSelectOption>
            <NativeSelectOption value="me">Me</NativeSelectOption>
            <NativeSelectOption value="unassigned">Unassigned</NativeSelectOption>
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="job-sort">Sort</Label>
          <NativeSelect id="job-sort" name="sort" defaultValue={filters.sort} className="w-full lg:w-36">
            <NativeSelectOption value="">Newest first</NativeSelectOption>
            <NativeSelectOption value="priority">Priority</NativeSelectOption>
            <NativeSelectOption value="updated">Recently updated</NativeSelectOption>
          </NativeSelect>
        </div>
      </div>
      <div className="flex gap-2">
        <Button type="submit">Search</Button>
        {hasJobFilters(filters) ? (
          <Button asChild variant="ghost">
            <Link href="/jobs">Clear</Link>
          </Button>
        ) : null}
      </div>
    </form>
  );
}

export function JobTable({ items }: { items: JobListItem[] }) {
  const now = Date.now();
  return (
    <Table aria-label="Jobs">
      <TableHeader>
        <TableRow>
          <TableHead>Job</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Location</TableHead>
          <TableHead>Must-haves</TableHead>
          <TableHead>Owner</TableHead>
          <TableHead>Received</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((job) => (
          <TableRow key={job.id}>
            <TableCell className="max-w-72">
              {/* No prefetch: Next.js 15.5 can drop a click that races one (vercel/next.js#98684). */}
              <Link href={`/jobs/${job.id}`} prefetch={false} className="font-medium underline-offset-4 hover:underline">
                {jobTitle(job)}
              </Link>
              <p className="truncate text-xs text-muted-foreground">
                {job.client?.name ?? "No client"}
                {job.openings > 1 ? ` · ${job.openings} openings` : ""}
              </p>
            </TableCell>
            <TableCell>
              <span className="flex flex-wrap gap-1">
                <JobStatusBadge status={job.status} />
                <PriorityBadge priority={job.priority} />
                <ParseBadge status={job.parse_status} />
              </span>
            </TableCell>
            <TableCell className="text-muted-foreground">{jobLocation(job)}</TableCell>
            <TableCell className="max-w-72 whitespace-normal">
              <SkillChips skills={job.must_have_skills} max={3} />
            </TableCell>
            <TableCell className="text-muted-foreground">{job.owner?.name ?? "Unassigned"}</TableCell>
            <TableCell className="text-muted-foreground">
              <RelativeTime value={job.received_at} now={now} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function JobPagination({ filters, total }: { filters: JobFilters; total: number }) {
  const pages = Math.max(1, Math.ceil(total / JOB_PAGE_SIZE));
  const page = Math.min(filters.page, pages);
  const firstShown = total === 0 ? 0 : (page - 1) * JOB_PAGE_SIZE + 1;
  const lastShown = Math.min(page * JOB_PAGE_SIZE, total);
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-4 text-sm">
      <p className="text-muted-foreground" aria-live="polite">
        {firstShown}–{lastShown} of {total} jobs
      </p>
      <div className="flex gap-2">
        {page > 1 ? (
          <Button asChild variant="outline" size="sm">
            <Link href={jobsHref(filters, page - 1)} rel="prev">
              Previous
            </Link>
          </Button>
        ) : (
          <Button variant="outline" size="sm" disabled>
            Previous
          </Button>
        )}
        {page < pages ? (
          <Button asChild variant="outline" size="sm">
            <Link href={jobsHref(filters, page + 1)} rel="next">
              Next
            </Link>
          </Button>
        ) : (
          <Button variant="outline" size="sm" disabled>
            Next
          </Button>
        )}
      </div>
    </nav>
  );
}
