import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { PullStrip } from "@/components/sources/pull-strip";
import { RecentPostings } from "@/components/sources/recent-postings";
import { SourcesView } from "@/components/sources/sources-view";
import { getSession, serverApi } from "@/lib/server-api";
import type { CatalogAdapter, PullSummary, RawPosting, Source } from "@/lib/sources";

export const metadata: Metadata = { title: "Requirement sources" };

export default async function SourcesPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  const canManage = session.user.role === "owner" || session.user.role === "admin";

  const [sources, catalog, postings, summary] = await Promise.all([
    serverApi<{ items: Source[] }>("/sources"),
    serverApi<{ adapters: CatalogAdapter[] }>("/sources/catalog"),
    serverApi<{ items: RawPosting[]; total: number }>("/raw-postings?limit=20"),
    serverApi<PullSummary>("/sources/summary"),
  ]);

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Settings"
        title="Requirement sources"
        description="Vendor inboxes and job boards that bring in C2C requirements on a schedule. Repeats are skipped, and a failing source never stops the others."
      />
      <PullStrip summary={summary} />
      <SourcesView initialSources={sources.items} catalog={catalog.adapters} canManage={canManage} />
      <RecentPostings postings={postings.items} total={postings.total} sources={sources.items} />
    </div>
  );
}
