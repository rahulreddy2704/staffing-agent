import Link from "next/link";

import { CandidateStatusBadge, SkillChips } from "@/components/candidates/badges";
import { RelativeTime } from "@/components/relative-time";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  PAGE_SIZE,
  candidatesHref,
  formatLocation,
  formatYears,
  workAuthorizationLabel,
  type CandidateFilters,
} from "@/lib/candidates";
import type { CandidateListItem } from "@/lib/types";

export function CandidateTable({ items }: { items: CandidateListItem[] }) {
  const now = Date.now();
  return (
    <Table aria-label="Candidates">
      <TableHeader>
        <TableRow>
          <TableHead>Name</TableHead>
          <TableHead>Location</TableHead>
          <TableHead>Skills</TableHead>
          <TableHead>Work auth</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Last contacted</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((candidate) => {
          const details = [candidate.title, formatYears(candidate.years_experience)].filter(Boolean).join(" · ");
          return (
            <TableRow key={candidate.id}>
              <TableCell className="max-w-64">
                {/* No prefetch: the target is dynamic (prefetch only fetches the loading shell),
                    and Next.js 15.5 can drop a click that races a pending prefetch (#98684). */}
                <Link
                  href={`/candidates/${candidate.id}`}
                  prefetch={false}
                  className="font-medium underline-offset-4 hover:underline focus-visible:underline"
                >
                  {candidate.full_name}
                </Link>
                {details ? <p className="truncate text-xs text-muted-foreground">{details}</p> : null}
              </TableCell>
              <TableCell className="text-muted-foreground">{formatLocation(candidate) ?? "—"}</TableCell>
              <TableCell className="max-w-72 whitespace-normal">
                <SkillChips skills={candidate.skills} max={4} />
              </TableCell>
              <TableCell className="text-muted-foreground">
                {workAuthorizationLabel(candidate.work_authorization) ?? "—"}
              </TableCell>
              <TableCell>
                <CandidateStatusBadge status={candidate.status} />
              </TableCell>
              <TableCell className="text-muted-foreground">
                {candidate.last_contacted_at ? <RelativeTime value={candidate.last_contacted_at} now={now} /> : "Never"}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

export function CandidatePagination({ filters, total }: { filters: CandidateFilters; total: number }) {
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const page = Math.min(filters.page, pages);
  const firstShown = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const lastShown = Math.min(page * PAGE_SIZE, total);
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-4 text-sm">
      <p className="text-muted-foreground" aria-live="polite">
        {firstShown}–{lastShown} of {total.toLocaleString("en-US")} candidates
      </p>
      <div className="flex gap-2">
        {page > 1 ? (
          <Button asChild variant="outline" size="sm">
            <Link href={candidatesHref(filters, page - 1)} rel="prev">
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
            <Link href={candidatesHref(filters, page + 1)} rel="next">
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
