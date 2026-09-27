import { Inbox } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Inbox" };

export default function InboxPage() {
  return (
    <div className="space-y-8">
      <PageHeader title="Inbox" description="Candidate replies across SMS and email." />
      <EmptyState
        icon={Inbox}
        title="No messages yet"
        description="Candidate replies to your SMS and email outreach will appear here."
      />
    </div>
  );
}
