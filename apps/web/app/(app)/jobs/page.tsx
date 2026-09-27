import { BriefcaseBusiness } from "lucide-react";
import type { Metadata } from "next";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Jobs" };

export default function JobsPage() {
  return (
    <div className="space-y-8">
      <PageHeader title="Jobs" description="Job orders from your clients and their best-matched candidates." />
      <EmptyState
        icon={BriefcaseBusiness}
        title="No job orders yet"
        description="Job orders you receive will appear here, with parsed requirements and ranked candidate matches."
      />
    </div>
  );
}
