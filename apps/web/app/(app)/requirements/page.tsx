import { ClipboardList, SearchX } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { PasteRequirement } from "@/components/requirements/paste-requirement";
import { C2CTabs, RequirementFiltersForm } from "@/components/requirements/requirement-filters";
import { RequirementGroupCard } from "@/components/requirements/requirement-group-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  REQUIREMENT_PAGE_SIZE,
  hasRequirementFilters,
  parseRequirementFilters,
  requirementQuery,
  requirementsHref,
  type RequirementFeed,
  type SourceRef,
  type VendorRef,
} from "@/lib/requirements";
import { getSession, serverApi } from "@/lib/server-api";

export const metadata: Metadata = { title: "Requirements" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default async function RequirementsPage({ searchParams }: { searchParams: SearchParams }) {
  const session = await getSession();
  if (!session) redirect("/login");
  if (!session.agency.bench_sales_enabled) redirect("/bench");

  const filters = parseRequirementFilters(await searchParams);
  const [requirements, vendors, sources] = await Promise.all([
    serverApi<RequirementFeed>(`/requirements?${requirementQuery(filters)}`),
    serverApi<{ items: VendorRef[] }>("/vendors?limit=100"),
    serverApi<{ items: SourceRef[] }>("/sources"),
  ]);
  const pages = Math.max(1, Math.ceil(requirements.total / REQUIREMENT_PAGE_SIZE));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Bench Sales"
        title="Requirements"
        description="C2C requirements from your vendors, one card per role: when several vendors post the same role, they're listed together."
        actions={<PasteRequirement />}
      />
      {requirements.total === 0 && !hasRequirementFilters(filters) ? (
        <EmptyState
          icon={ClipboardList}
          title="No C2C requirements yet"
          description="Paste a vendor's requirement email, or connect your requirements inbox and job boards under Settings → Requirement sources."
        />
      ) : (
        <Card>
          <CardContent className="gap-5">
            <C2CTabs filters={filters} />
            <RequirementFiltersForm filters={filters} vendors={vendors.items} sources={sources.items} />
            {requirements.groups.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-center">
                <SearchX className="size-6 text-muted-foreground" aria-hidden="true" />
                <p className="font-medium">No requirements match these filters</p>
                {filters.c2c === "only" ? (
                  <p className="text-sm text-muted-foreground">
                    Only C2C roles are shown.{" "}
                    <Link href={requirementsHref(filters, { c2c: "include_unknown" })} className="underline">
                      Include roles that don&apos;t say
                    </Link>
                  </p>
                ) : null}
              </div>
            ) : (
              <>
                <p className="text-sm text-muted-foreground" aria-live="polite">
                  {requirements.total === 1 ? "1 role" : `${requirements.total} roles`}
                </p>
                <div className="space-y-3">
                  {requirements.groups.map((group) => (
                    <RequirementGroupCard key={group.group_id} group={group} />
                  ))}
                </div>
                {pages > 1 ? (
                  <nav aria-label="Pages" className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">
                      Page {filters.page} of {pages}
                    </span>
                    <span className="flex gap-2">
                      {filters.page > 1 ? (
                        <Button asChild size="sm" variant="outline">
                          <Link href={requirementsHref(filters, { page: filters.page - 1 })}>Previous</Link>
                        </Button>
                      ) : null}
                      {filters.page < pages ? (
                        <Button asChild size="sm" variant="outline">
                          <Link href={requirementsHref(filters, { page: filters.page + 1 })}>Next</Link>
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
