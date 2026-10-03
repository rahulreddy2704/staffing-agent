import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { PrescreenSettingsForm } from "@/components/prescreen/prescreen-settings-form";
import { canManageOutreach } from "@/lib/outreach";
import type { PrescreenSettings } from "@/lib/prescreen";
import { getSession, serverApi } from "@/lib/server-api";

export const metadata: Metadata = { title: "Pre-screen" };

export default async function PrescreenSettingsPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  const settings = await serverApi<PrescreenSettings>("/prescreen/settings");
  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Pre-screen" description="The short chat interested candidates get: your questions and the knockout rules." />
      <PrescreenSettingsForm initial={settings} canManage={canManageOutreach(session.user.role)} />
    </div>
  );
}
