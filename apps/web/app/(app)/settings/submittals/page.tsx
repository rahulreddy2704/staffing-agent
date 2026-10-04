import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { SubmittalSettingsForm } from "@/components/submittals/submittal-settings-form";
import { canManageOutreach } from "@/lib/outreach";
import { getSession, serverApi } from "@/lib/server-api";

export const metadata: Metadata = { title: "Submittals" };

export default async function SubmittalSettingsPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  const settings = await serverApi<{ duplicate_window_days: number }>("/submittals/settings");
  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Submittals" description="The duplicate guard for submittals to clients." />
      <SubmittalSettingsForm initial={settings.duplicate_window_days} canManage={canManageOutreach(session.user.role)} />
    </div>
  );
}
