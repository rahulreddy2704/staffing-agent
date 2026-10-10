import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { RulesManager } from "@/components/nudges/rules-manager";
import { PageHeader } from "@/components/page-header";
import type { Rules } from "@/lib/nudges";
import { canManageOutreach } from "@/lib/outreach";
import { getSession, serverApi } from "@/lib/server-api";
import type { JobList } from "@/lib/types";

export const metadata: Metadata = { title: "Follow-ups" };

export default async function FollowUpSettingsPage() {
  const session = await getSession();
  if (!session) redirect("/login");

  const [rules, jobs] = await Promise.all([
    serverApi<Rules>("/nudges/rules"),
    // Open jobs, for previewing messages with real values.
    serverApi<JobList>("/jobs?status=active&status=on_hold&limit=50"),
  ]);

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Settings"
        title="Follow-ups"
        description="When StaffPilot nudges candidates and reminds you. Texts and emails go out through Outreach, so consent, opt-outs, quiet hours and limits apply, and a reply stops the sequence."
      />
      <RulesManager initial={rules} canManage={canManageOutreach(session.user.role)} jobs={jobs.items.map((job) => ({ id: job.id, title: job.title }))} />
    </div>
  );
}
