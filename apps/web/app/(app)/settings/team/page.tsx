import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { BenchSalesCard, RecruitmentCard } from "@/components/settings/feature-cards";
import { MembersCard } from "@/components/team/members-card";
import { TeamInvites } from "@/components/team/team-invites";
import { ServerApiError, getSession, serverApi } from "@/lib/server-api";
import type { Invite, ListResponse, User } from "@/lib/types";

export const metadata: Metadata = { title: "Team" };

async function loadInvites(): Promise<Invite[] | null> {
  try {
    const data = await serverApi<ListResponse<Invite>>("/invites");
    return data.items;
  } catch (error) {
    // The API is the authority on roles: a 403 just means no invite management here.
    if (error instanceof ServerApiError && error.status === 403) return null;
    throw error;
  }
}

export default async function TeamPage() {
  const session = await getSession();
  if (!session) redirect("/login");

  const { user, agency } = session;
  const canManage = user.role === "owner" || user.role === "admin";

  const [members, invites] = await Promise.all([
    serverApi<ListResponse<User>>("/users"),
    canManage ? loadInvites() : Promise.resolve(null),
  ]);

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Settings"
        title="Team"
        description={
          invites ? `Invite teammates and manage who can access ${agency.name}.` : `People who can access ${agency.name}.`
        }
      />
      {invites ? <TeamInvites initialInvites={invites} /> : null}
      <MembersCard members={members.items} currentUserId={user.id} viewerRole={user.role} />
      {canManage ? (
        <>
          <RecruitmentCard agency={agency} />
          <BenchSalesCard agency={agency} />
        </>
      ) : null}
    </div>
  );
}
