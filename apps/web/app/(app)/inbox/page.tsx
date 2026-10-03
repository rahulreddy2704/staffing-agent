import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { InboxView } from "@/components/outreach/inbox-view";
import type { OutreachSettings } from "@/lib/outreach";
import { serverApi } from "@/lib/server-api";

export const metadata: Metadata = { title: "Inbox" };

export default async function InboxPage() {
  const settings = await serverApi<OutreachSettings>("/outreach/settings");

  return (
    <div className="space-y-6">
      <PageHeader title="Inbox" description="Candidates' replies to your texts and emails. New ones show up within a minute." />
      <InboxView devSms={settings.sms_backend === "console"} />
    </div>
  );
}
