import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { AgencyView } from "@/components/analytics/agency-view";
import { FilterBar } from "@/components/analytics/filter-bar";
import { RecruiterView } from "@/components/analytics/recruiter-view";
import { PageHeader } from "@/components/page-header";
import { apiQuery, pageHref, parseFilters, shortDay, type AgencyDashboard, type MyView } from "@/lib/analytics";
import { getSession, serverApi } from "@/lib/server-api";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Analytics" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/**
 * Owners and admins get the agency's numbers (and any recruiter's own view); a recruiter gets
 * their own. The recruiting gate in layout.tsx keeps the page closed while Recruitment is off.
 */
export default async function AnalyticsPage({ searchParams }: { searchParams: SearchParams }) {
  const session = await getSession();
  if (!session) redirect("/login");

  const admin = session.user.role === "owner" || session.user.role === "admin";
  const parsed = parseFilters(await searchParams);
  const view = admin && parsed.view === "agency" ? "agency" : "me";
  const filters = { ...parsed, view, recruiter: admin ? parsed.recruiter : "" } as const;
  const query = apiQuery(filters);

  const page =
    view === "agency"
      ? ({ view, data: await serverApi<AgencyDashboard>(`/analytics/dashboard?${query}`) } as const)
      : ({ view, data: await serverApi<MyView>(`/analytics/me?${query}`) } as const);
  const { range, options } = page.data;
  const who = page.view === "me" ? page.data.recruiter.name : null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Recruiting"
        title="Analytics"
        description={`${who ? `${who}: ` : ""}${shortDay(range.start)} to ${shortDay(range.end)}. Days are counted in UTC.`}
        actions={
          admin ? (
            <nav aria-label="View" className="flex rounded-md border p-0.5">
              {(["agency", "me"] as const).map((item) => (
                <Link
                  key={item}
                  href={pageHref(filters, { view: item, recruiter: item === view ? filters.recruiter : "" })}
                  aria-current={item === view && !(item === "me" && filters.recruiter) ? "page" : undefined}
                  className={cn("rounded px-3 py-1 text-sm", item === view ? "bg-secondary font-medium" : "text-muted-foreground hover:text-foreground")}
                >
                  {item === "agency" ? "Agency" : "My view"}
                </Link>
              ))}
            </nav>
          ) : null
        }
      />

      <FilterBar filters={filters} options={options} range={{ start: range.start, end: range.end }} showRecruiter={view === "agency"} now={Date.parse(page.data.generated_at)} />

      {page.view === "agency" ? <AgencyView data={page.data} filters={filters} /> : <RecruiterView data={page.data} filters={filters} />}
    </div>
  );
}
