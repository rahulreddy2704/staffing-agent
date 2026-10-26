import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PathTrail } from "@/components/path-trail";
import { ImportView } from "@/components/candidates/import-view";
import { PageHeader } from "@/components/page-header";
import { ServerApiError, serverApi } from "@/lib/server-api";
import type { CandidateImportDetail } from "@/lib/types";

export const metadata: Metadata = { title: "Import" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function ImportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  let detail: CandidateImportDetail;
  try {
    detail = await serverApi<CandidateImportDetail>(`/candidate-imports/${id}`);
  } catch (error) {
    if (error instanceof ServerApiError && error.status === 404) notFound();
    throw error;
  }

  const title = detail.kind === "csv" ? (detail.filename ?? "CSV import") : "Resume upload";
  return (
    <div className="space-y-6">
      <PathTrail
        trail={[
          { label: "Candidates", href: "/candidates" },
          { label: "Import", href: "/candidates/import" },
          { label: title },
        ]}
      />
      <PageHeader back eyebrow="Candidates" title={title} />
      <ImportView initial={detail} />
    </div>
  );
}
