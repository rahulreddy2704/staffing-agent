import { Armchair, SearchX } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { AddConsultants } from "@/components/bench/add-consultants";
import { BenchFiltersForm, BenchStatusTabs } from "@/components/bench/bench-filters";
import { BenchTable } from "@/components/bench/bench-table";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { BENCH_PAGE_SIZE, benchHref, benchQuery, hasBenchFilters, parseBenchFilters, type BenchList } from "@/lib/bench";
import { getSession, serverApi } from "@/lib/server-api";
import type { ListResponse, User } from "@/lib/types";

export const metadata: Metadata = { title: "Bench" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default async function BenchPage({ searchParams }: { searchParams: SearchParams }) {
  const session = await getSession();
  if (!session) redirect("/login");
  const canManage = session.user.role === "owner" || session.user.role === "admin";

  if (!session.agency.bench_sales_enabled) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Bench Sales" title="Bench" />
        <EmptyState
          icon={Armchair}
          title="Bench Sales is turned off"
          description={
            canManage
              ? "Turn it on in Settings to market your consultants to C2C requirements."
              : "An owner or admin can turn it on in Settings."
          }
        />
        {canManage ? (
          <Button asChild variant="outline">
            <Link href="/settings/team">Open Settings</Link>
          </Button>
        ) : null}
      </div>
    );
  }

  const filters = parseBenchFilters(await searchParams);
  const [bench, team] = await Promise.all([
    serverApi<BenchList>(`/bench?${benchQuery(filters)}`),
    serverApi<ListResponse<User>>("/users"),
  ]);
  const active = team.items.filter((user) => user.is_active);
  const onBench = Object.values(bench.counts).reduce((sum, count) => sum + count, 0);
  const pages = Math.max(1, Math.ceil(bench.total / BENCH_PAGE_SIZE));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Bench Sales"
        title="Bench"
        description="Your consultants between projects: how long they've waited, who's marketing them, their visa and target rate."
        actions={<AddConsultants />}
      />
      {onBench === 0 && !hasBenchFilters(filters) ? (
        <EmptyState
          icon={Armchair}
          title="No one on the bench yet"
          description="Add consultants from your candidates, or mark a candidate as on the bench from their profile."
        />
      ) : (
        <Card>
          <CardContent className="gap-5">
            <BenchStatusTabs filters={filters} counts={bench.counts} />
            <BenchFiltersForm filters={filters} team={active} />
            {bench.items.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <SearchX className="size-6 text-muted-foreground" aria-hidden="true" />
                <p className="font-medium">No consultants match these filters</p>
              </div>
            ) : (
              <>
                <BenchTable items={bench.items} team={active} />
                {pages > 1 ? (
                  <nav aria-label="Pages" className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">
                      Page {filters.page} of {pages} · {bench.total} consultants
                    </span>
                    <span className="flex gap-2">
                      {filters.page > 1 ? (
                        <Button asChild size="sm" variant="outline">
                          <Link href={benchHref(filters, { page: filters.page - 1 })}>Previous</Link>
                        </Button>
                      ) : null}
                      {filters.page < pages ? (
                        <Button asChild size="sm" variant="outline">
                          <Link href={benchHref(filters, { page: filters.page + 1 })}>Next</Link>
                        </Button>
                      ) : null}
                    </span>
                  </nav>
                ) : null}
              </>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
