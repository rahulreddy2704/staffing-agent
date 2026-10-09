import { CircleAlert, SearchX, Upload, Users } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { CandidateFiltersForm } from "@/components/candidates/candidate-filters";
import { CandidatePagination, CandidateTable } from "@/components/candidates/candidate-table";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { personNoun } from "@/lib/access";
import { candidateQuery, hasFilters, parseFilters } from "@/lib/candidates";
import { getSession, serverApi } from "@/lib/server-api";
import type { CandidateList, ListResponse, Resume } from "@/lib/types";

export const metadata: Metadata = { title: "Candidates" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default async function CandidatesPage({ searchParams }: { searchParams: SearchParams }) {
  const filters = parseFilters(await searchParams);
  const [list, failed, session] = await Promise.all([
    serverApi<CandidateList>(`/candidates?${candidateQuery(filters)}`),
    serverApi<ListResponse<Resume>>("/resumes?status=failed&limit=100"),
    getSession(),
  ]);
  const noun = session && personNoun(session.agency) === "consultant" ? "consultants" : "candidates";
  const filtered = hasFilters(filters);

  return (
    <div className="space-y-6">
      <PageHeader
        title={noun === "candidates" ? "Candidates" : "Consultants"}
        description={`Your agency's ${noun}: parsed resumes and imports, searchable by skill, location and more.`}
        actions={
          <Button asChild>
            <Link href="/candidates/import">
              <Upload aria-hidden="true" />
              Add {noun}
            </Link>
          </Button>
        }
      />

      {failed.items.length > 0 ? (
        <Alert>
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>
              {failed.items.length === 1 ? "1 resume couldn't be parsed." : `${failed.items.length} resumes couldn't be parsed.`}{" "}
              <Link href="/candidates/import#needs-attention" className="font-medium underline underline-offset-4">
                Review and retry
              </Link>
            </p>
          </AlertDescription>
        </Alert>
      ) : null}

      {list.total === 0 && !filtered ? (
        <EmptyState
          icon={Users}
          title={`No ${noun} yet`}
          description="Upload resumes (PDF or Word) or import a CSV export from your ATS. Each resume is parsed into a searchable profile."
        />
      ) : (
        <Card>
          <CardContent className="gap-6">
            <CandidateFiltersForm filters={filters} />
            {list.items.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <SearchX className="size-6 text-muted-foreground" aria-hidden="true" />
                <p className="font-medium">No {noun} match these filters</p>
                <p className="text-sm text-muted-foreground">Try fewer skills or a broader location.</p>
              </div>
            ) : (
              <>
                <CandidateTable items={list.items} />
                <CandidatePagination filters={filters} total={list.total} />
              </>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
