import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache } from "react";

import { PathTrail } from "@/components/path-trail";
import { ActivityItems } from "@/components/dashboard/recent-activity";
import { JobView } from "@/components/jobs/job-view";
import { jobTitle } from "@/lib/jobs";
import { ServerApiError, serverApi } from "@/lib/server-api";
import type { Activity, Client, JobDetail, ListResponse, User } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Params = Promise<{ id: string }>;

// cache(): generateMetadata and the page share one request.
const loadJob = cache(async (id: string): Promise<JobDetail> => {
  if (!UUID.test(id)) notFound();
  try {
    return await serverApi<JobDetail>(`/jobs/${id}`);
  } catch (error) {
    if (error instanceof ServerApiError && error.status === 404) notFound();
    throw error;
  }
});

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { id } = await params;
  return { title: jobTitle(await loadJob(id)) };
}

export default async function JobPage({ params }: { params: Params }) {
  const { id } = await params;
  const [job, activity, clients, team] = await Promise.all([
    loadJob(id),
    serverApi<ListResponse<Activity>>(`/jobs/${id}/activity?limit=30`),
    serverApi<ListResponse<Client>>("/clients?limit=500"),
    serverApi<ListResponse<User>>("/users"),
  ]);
  const timeline = activity.items.length ? (
    <ActivityItems items={activity.items} />
  ) : (
    <p className="text-sm text-muted-foreground">No activity yet.</p>
  );

  return (
    <div className="space-y-6">
      <PathTrail trail={[{ label: "Jobs", href: "/jobs" }, { label: jobTitle(job) }]} />
      <JobView key={job.id} initial={job} clients={clients.items} team={team.items} timeline={timeline} />
    </div>
  );
}
