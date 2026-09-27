import { Users } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Candidates" };

export default function CandidatesPage() {
  return (
    <div className="space-y-8">
      <PageHeader title="Candidates" description="Your agency's candidate database." />
      <EmptyState
        icon={Users}
        title="No candidates yet"
        description="Candidates you upload or import will appear here, with parsed resumes and searchable skills."
      />
    </div>
  );
}
