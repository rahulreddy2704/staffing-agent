import { FileCheck } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Submittals" };

export default function SubmittalsPage() {
  return (
    <div className="space-y-8">
      <PageHeader title="Submittals" description="Review and approve candidates before they go to a client." />
      <EmptyState
        icon={FileCheck}
        title="No submittals yet"
        description="Candidate submittals waiting for your approval will appear here before anything is sent to a client."
      />
    </div>
  );
}
