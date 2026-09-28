import { BriefcaseBusiness, Plus, SearchX } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { JobFiltersForm, JobPagination, JobTable } from "@/components/jobs/job-table";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { hasJobFilters, jobQuery, parseJobFilters } from "@/lib/jobs";
import { serverApi } from "@/lib/server-api";
import type { JobList } from "@/lib/types";

export const metadata: Metadata = { title: "Jobs" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default async function JobsPage({ searchParams }: { searchParams: SearchParams }) {
  const filters = parseJobFilters(await searchParams);
  const list = await serverApi<JobList>(`/jobs?${jobQuery(filters)}`);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Jobs"
        description="Job orders from your clients: pasted, typed in or emailed, then reviewed and activated."
        actions={
          <Button asChild>
            <Link href="/jobs/new">
              <Plus aria-hidden="true" />
              New job order
            </Link>
          </Button>
        }
      />
      {list.total === 0 && !hasJobFilters(filters) ? (
        <EmptyState
          icon={BriefcaseBusiness}
          title="No open job orders"
          description="Paste a job description, type one in, or forward a client's email to your agency's job order address."
        />
      ) : (
        <Card>
          <CardContent className="gap-6">
            <JobFiltersForm filters={filters} />
            {list.items.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <SearchX className="size-6 text-muted-foreground" aria-hidden="true" />
                <p className="font-medium">No jobs match these filters</p>
              </div>
            ) : (
              <>
                <JobTable items={list.items} />
                <JobPagination filters={filters} total={list.total} />
              </>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
