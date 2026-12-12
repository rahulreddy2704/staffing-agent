import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense, cache } from "react";

import { PathTrail } from "@/components/path-trail";
import { ActivityItems } from "@/components/dashboard/recent-activity";
import { RequirementView } from "@/components/requirements/requirement-view";
import { requirementTitle, type RequirementDetail } from "@/lib/requirements";
import { ServerApiError, serverApi } from "@/lib/server-api";
import type { Activity, ListResponse } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Params = Promise<{ id: string }>;

// cache(): generateMetadata and the page share one request.
const loadRequirement = cache(async (id: string): Promise<RequirementDetail> => {
  if (!UUID.test(id)) notFound();
  try {
    return await serverApi<RequirementDetail>(`/requirements/${id}`);
  } catch (error) {
    if (error instanceof ServerApiError && error.status === 404) notFound();
    throw error;
  }
});

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { id } = await params;
  return { title: requirementTitle(await loadRequirement(id)) };
}

export default async function RequirementPage({ params }: { params: Params }) {
  const { id } = await params;
  const [item, activity] = await Promise.all([
    loadRequirement(id),
    // A requirement is a job order, so its timeline is the job's.
    serverApi<ListResponse<Activity>>(`/jobs/${id}/activity?limit=30`),
  ]);
  const timeline = activity.items.length ? (
    <ActivityItems items={activity.items} />
  ) : (
    <p className="text-sm text-muted-foreground">No activity yet.</p>
  );
  return (
    <div className="space-y-6">
      <PathTrail trail={[{ label: "Requirements", href: "/requirements" }, { label: requirementTitle(item) }]} />
      {/* RequirementView reads useSearchParams; the boundary keeps its suspend off the layout. */}
      <Suspense fallback={null}>
        <RequirementView key={item.id} initial={item} timeline={timeline} />
      </Suspense>
    </div>
  );
}
