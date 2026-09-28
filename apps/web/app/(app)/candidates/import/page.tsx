import type { Metadata } from "next";

import { CandidateImporter } from "@/components/candidates/candidate-importer";
import { FailedResumes, RecentImports } from "@/components/candidates/import-lists";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { serverApi } from "@/lib/server-api";
import type { CandidateImport, ListResponse, Resume } from "@/lib/types";

export const metadata: Metadata = { title: "Add candidates" };

export default async function ImportCandidatesPage() {
  const [imports, failed] = await Promise.all([
    serverApi<ListResponse<CandidateImport>>("/candidate-imports?limit=10"),
    serverApi<ListResponse<Resume>>("/resumes?status=failed&limit=100"),
  ]);

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Candidates"
        title="Add candidates"
        description="Resumes are parsed by AI into searchable profiles. The same person uploaded twice is merged, not duplicated."
      />
      <div className="grid items-start gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardContent>
            <CandidateImporter />
          </CardContent>
        </Card>
        <div className="space-y-6 lg:col-span-2">
          <section aria-labelledby="needs-attention-title" id="needs-attention" className="scroll-mt-6">
            <Card>
              <CardHeader>
                <CardTitle>
                  <h2 id="needs-attention-title">Needs attention</h2>
                </CardTitle>
                <CardDescription>Resumes that couldn&apos;t be parsed. Fix the cause, or retry.</CardDescription>
              </CardHeader>
              <CardContent>
                <FailedResumes items={failed.items} />
              </CardContent>
            </Card>
          </section>
          <section aria-labelledby="recent-imports-title">
            <Card>
              <CardHeader>
                <CardTitle>
                  <h2 id="recent-imports-title">Recent imports</h2>
                </CardTitle>
              </CardHeader>
              <CardContent>
                <RecentImports items={imports.items} />
              </CardContent>
            </Card>
          </section>
        </div>
      </div>
    </div>
  );
}
