import { ListChecks, SearchX } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { EmptyState } from "@/components/empty-state";
import { RefreshHotlists } from "@/components/hotlists/refresh-hotlists";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { daysOnBenchLabel } from "@/lib/bench";
import { workAuthorizationLabel } from "@/lib/candidates";
import { formatRelativeTime } from "@/lib/format";
import {
  HOTLIST_PAGE_SIZE,
  hotlistQuery,
  hotlistsHref,
  jobFor,
  jobHref,
  parseHotlistFilters,
  type HotlistOverview,
  type HotlistSummary,
} from "@/lib/hotlists";
import { getSession, serverApi } from "@/lib/server-api";
import type { ListResponse, User } from "@/lib/types";

export const metadata: Metadata = { title: "Hotlists" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function runLine(summary: HotlistSummary): string {
  const { run } = summary;
  if (!run) return "No hotlist yet";
  if (run.status === "queued") return "Refreshing…";
  if (run.status === "failed") return run.error ?? "The last refresh failed";
  return `Updated ${run.completed_at ? formatRelativeTime(run.completed_at) : ""}`.trim();
}

function ConsultantCard({ summary }: { summary: HotlistSummary }) {
  const { consultant, counts, top } = summary;
  const facts = [consultant.title, workAuthorizationLabel(consultant.work_authorization), `${daysOnBenchLabel(consultant.days_on_bench)} on the bench`, consultant.marketing_owner ? `Owner: ${consultant.marketing_owner.name}` : "No owner"].filter(Boolean);
  return (
    <li className="rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <Link href={`/bench/hotlists/${consultant.id}`} className="font-medium underline-offset-4 hover:underline">
            {consultant.full_name}
          </Link>
          <p className="text-sm text-muted-foreground">{facts.join(" · ")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge variant="secondary">{counts.new} new</Badge>
          <Badge variant="outline">{counts.shortlisted} shortlisted</Badge>
          <span className={summary.run?.status === "failed" ? "text-destructive" : "text-muted-foreground"}>{runLine(summary)}</span>
        </div>
      </div>
      {top.length ? (
        <ol className="mt-3 divide-y text-sm" aria-label={`Top jobs for ${consultant.full_name}`}>
          {top.map((item) => (
            <li key={item.id} className="flex items-center justify-between gap-3 py-1.5">
              <span className="min-w-0 truncate">
                <span className="mr-2 text-muted-foreground tabular-nums">#{item.rank}</span>
                <Link href={jobHref(item.job)} className="underline-offset-4 hover:underline">
                  {item.job.title ?? "Untitled job"}
                </Link>
                {jobFor(item.job) ? <span className="text-muted-foreground"> · {jobFor(item.job)}</span> : null}
              </span>
              <span className="shrink-0 font-medium tabular-nums">{item.score}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-3 text-sm text-muted-foreground">No open job fits right now.</p>
      )}
    </li>
  );
}

export default async function HotlistsPage({ searchParams }: { searchParams: SearchParams }) {
  const session = await getSession();
  if (!session) redirect("/login");
  if (!session.agency.bench_sales_enabled) redirect("/bench");

  const filters = parseHotlistFilters(await searchParams);
  const [overview, team] = await Promise.all([
    serverApi<HotlistOverview>(`/hotlists?${hotlistQuery(filters)}`),
    serverApi<ListResponse<User>>("/users"),
  ]);
  const active = team.items.filter((user) => user.is_active);
  const pages = Math.max(1, Math.ceil(overview.total / HOTLIST_PAGE_SIZE));
  const filtered = Boolean(filters.owner || filters.q);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Bench Sales"
        title="Hotlists"
        description="Each consultant's best open requirements, ranked every morning and whenever new ones come in. Jobs their visa, tax terms, rate or location rule out never show."
        actions={<RefreshHotlists refreshing={overview.refreshing} />}
      />
      <Card>
        <CardContent className="gap-5">
          <form method="get" className="flex flex-wrap items-end gap-3" aria-label="Filter hotlists">
            <div className="space-y-1.5">
              <Label htmlFor="hotlist-owner">Marketing owner</Label>
              <NativeSelect id="hotlist-owner" name="owner" defaultValue={filters.owner}>
                <NativeSelectOption value="">Everyone</NativeSelectOption>
                <NativeSelectOption value="me">Mine</NativeSelectOption>
                <NativeSelectOption value="unassigned">No owner</NativeSelectOption>
                {active.map((user) => (
                  <NativeSelectOption key={user.id} value={user.id}>
                    {user.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <div className="min-w-48 flex-1 space-y-1.5">
              <Label htmlFor="hotlist-q">Search consultants</Label>
              <Input id="hotlist-q" name="q" defaultValue={filters.q} placeholder="Name, title or skill" maxLength={200} />
            </div>
            <Button type="submit" variant="outline">
              Show
            </Button>
          </form>

          {overview.items.length === 0 ? (
            filtered ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <SearchX className="size-6 text-muted-foreground" aria-hidden="true" />
                <p className="font-medium">No consultants match these filters</p>
              </div>
            ) : (
              <EmptyState
                icon={ListChecks}
                title="No one is being marketed"
                description="Hotlists are for consultants on the bench with status On bench or Marketing. Set those on the Bench page."
              />
            )
          ) : (
            <>
              <ul className="space-y-3" aria-label="Consultants">
                {overview.items.map((summary) => (
                  <ConsultantCard key={summary.consultant.id} summary={summary} />
                ))}
              </ul>
              {pages > 1 ? (
                <nav aria-label="Pages" className="flex items-center justify-between text-sm">
                  <span className="text-muted-foreground">
                    Page {filters.page} of {pages} · {overview.total} consultants
                  </span>
                  <span className="flex gap-2">
                    {filters.page > 1 ? (
                      <Button asChild size="sm" variant="outline">
                        <Link href={hotlistsHref(filters, { page: filters.page - 1 })}>Previous</Link>
                      </Button>
                    ) : null}
                    {filters.page < pages ? (
                      <Button asChild size="sm" variant="outline">
                        <Link href={hotlistsHref(filters, { page: filters.page + 1 })}>Next</Link>
                      </Button>
                    ) : null}
                  </span>
                </nav>
              ) : null}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
