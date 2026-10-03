import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { OutreachSettingsForm } from "@/components/outreach/outreach-settings-form";
import { TemplatesManager } from "@/components/outreach/templates-manager";
import { PageHeader } from "@/components/page-header";
import { canManageOutreach, type MessageTemplate, type OutreachSettings } from "@/lib/outreach";
import { getSession, serverApi } from "@/lib/server-api";
import type { JobList } from "@/lib/types";

export const metadata: Metadata = { title: "Outreach" };

export default async function OutreachSettingsPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  const canManage = canManageOutreach(session.user.role);

  const [settings, templates, jobs] = await Promise.all([
    serverApi<OutreachSettings>("/outreach/settings"),
    serverApi<MessageTemplate[]>("/outreach/templates"),
    // Open jobs, for previewing templates with real values.
    serverApi<JobList>("/jobs?status=active&status=on_hold&limit=50"),
  ]);

  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Outreach" description="How texts and emails to candidates go out: your texting number, compliance details, limits and templates." />
      <OutreachSettingsForm initial={settings} canManage={canManage} />
      <TemplatesManager initial={templates} canManage={canManage} jobs={jobs.items.map((job) => ({ id: job.id, title: job.title }))} />
    </div>
  );
}
