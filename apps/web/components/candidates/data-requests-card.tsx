"use client";

import { Download } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormAlert } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { API_PREFIX } from "@/lib/constants";

/** Owners and admins answer a candidate's data request: export, anonymise or delete. */
export function DataRequestsCard({ candidateId, name }: { candidateId: string; name: string }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: "anonymise" | "delete") {
    const question =
      action === "delete"
        ? `Permanently delete ${name} and their resumes, messages, matches and screens? This can't be undone. Opt-outs stay on record.`
        : `Anonymise ${name}? Their name, contact details, skills and resume files are removed for good; submissions already sent stay.`;
    if (!window.confirm(question)) return;
    setPending(true);
    setError(null);
    try {
      if (action === "delete") {
        await api<void>(`/candidates/${candidateId}`, { method: "DELETE" });
        router.replace("/candidates");
      } else {
        await api(`/candidates/${candidateId}/anonymise`, { method: "POST" });
        router.refresh();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="data-requests-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="data-requests-title">Data requests</h2>
          </CardTitle>
          <CardDescription>When this person asks for their data, or for it to be removed.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <FormAlert message={error} />
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline" size="sm">
              <a href={`${API_PREFIX}/candidates/${candidateId}/export`} download>
                <Download aria-hidden="true" />
                Export data
              </a>
            </Button>
            <Button variant="outline" size="sm" disabled={pending} onClick={() => void run("anonymise")}>
              Anonymise
            </Button>
            <Button variant="destructive" size="sm" disabled={pending} onClick={() => void run("delete")}>
              Delete candidate
            </Button>
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
