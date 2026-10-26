import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache } from "react";

import { BenchCard } from "@/components/bench/bench-card";
import { PathTrail } from "@/components/path-trail";
import { DataRequestsCard } from "@/components/candidates/data-requests-card";
import { ExperienceCard } from "@/components/candidates/experience-card";
import { ProfileCard } from "@/components/candidates/profile-card";
import { ResumeViewer } from "@/components/candidates/resume-viewer";
import { ActivityItems } from "@/components/dashboard/recent-activity";
import { CandidateConversations } from "@/components/outreach/candidate-conversations";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { canUseRecruiting, personNoun } from "@/lib/access";
import { formatLocation } from "@/lib/candidates";
import type { Thread } from "@/lib/outreach";
import { ServerApiError, getSession, serverApi } from "@/lib/server-api";
import type { Activity, CandidateDetail, ListResponse, User } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Params = Promise<{ id: string }>;

// cache(): generateMetadata and the page share one request.
const loadCandidate = cache(async (id: string): Promise<CandidateDetail> => {
  if (!UUID.test(id)) notFound();
  try {
    return await serverApi<CandidateDetail>(`/candidates/${id}`);
  } catch (error) {
    if (error instanceof ServerApiError && error.status === 404) notFound();
    throw error;
  }
});

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { id } = await params;
  const candidate = await loadCandidate(id);
  return { title: candidate.full_name };
}

export default async function CandidatePage({ params }: { params: Params }) {
  const { id } = await params;
  const [candidate, activity, session, team] = await Promise.all([
    loadCandidate(id),
    serverApi<ListResponse<Activity>>(`/candidates/${id}/activity?limit=30`),
    getSession(),
    serverApi<ListResponse<User>>("/users"),
  ]);
  // Conversations are a Recruitment feature, and the API refuses them to everyone else.
  const recruiting = Boolean(session && canUseRecruiting(session.user, session.agency));
  const threads = recruiting ? await serverApi<Thread[]>(`/candidates/${id}/threads`) : null;
  const showBench = Boolean(session?.agency.bench_sales_enabled) || candidate.is_bench;
  const isAdmin = session?.user.role === "owner" || session?.user.role === "admin";
  const subtitle = [candidate.title, formatLocation(candidate)].filter(Boolean).join(" · ");

  const consultant = session && personNoun(session.agency) === "consultant";

  return (
    <div className="space-y-6">
      <PathTrail trail={[{ label: consultant ? "Consultants" : "Candidates", href: "/candidates" }, { label: candidate.full_name }]} />
      <PageHeader back eyebrow={consultant ? "Consultant" : "Candidate"} title={candidate.full_name} description={subtitle || undefined} />
      <div className="grid items-start gap-6 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-3">
          <ProfileCard initial={candidate} />
          <ResumeViewer candidateId={candidate.id} resumes={candidate.resumes} />
        </div>
        <div className="space-y-6 lg:col-span-2">
          {threads ? <CandidateConversations threads={threads} /> : null}
          {showBench ? <BenchCard initial={candidate} team={team.items.filter((user) => user.is_active)} /> : null}
          <ExperienceCard profile={candidate.profile} />
          <section aria-labelledby="timeline-title">
            <Card>
              <CardHeader>
                <CardTitle>
                  <h2 id="timeline-title">Activity</h2>
                </CardTitle>
                <CardDescription>Uploads, parses, merges and edits.</CardDescription>
              </CardHeader>
              <CardContent>
                {activity.items.length ? (
                  <ActivityItems items={activity.items} />
                ) : (
                  <p className="text-sm text-muted-foreground">No activity yet.</p>
                )}
              </CardContent>
            </Card>
          </section>
          {isAdmin ? <DataRequestsCard candidateId={candidate.id} name={candidate.full_name} /> : null}
        </div>
      </div>
    </div>
  );
}
