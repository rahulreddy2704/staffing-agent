import { CircleAlert, CircleCheck } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { serverApi } from "@/lib/server-api";
import type { SystemStatus } from "@/lib/types";

const MISSING: Record<keyof SystemStatus, string> = {
  ai_key: "AI isn't set up: resumes and job orders aren't read for you, and matches are ranked by rules.",
  embeddings_key: "Smart matching isn't set up: candidates are found by filters and keywords only.",
  email_backend_real: "Email isn't connected: invites and outreach emails are logged on the server, not sent.",
  sms_backend_real: "Texting isn't connected: texts are logged on the server, not sent.",
  storage_s3: "Files are kept on the server's own disk rather than cloud storage.",
  signup_code_set: "Anyone who finds the signup page can create a workspace: no access code is set.",
  virus_scan: "Virus scan OFF: resume files aren't checked for malware. Uploads are refused outside development until CLAMAV_HOST is set.",
};

/** For owners: what the server still needs, in plain words (GET /system/status). */
export async function SetupStatusCard({ className }: { className?: string }) {
  const status = await serverApi<SystemStatus>("/system/status");
  const missing = (Object.keys(MISSING) as (keyof SystemStatus)[]).filter((key) => !status[key]);
  return (
    <section aria-labelledby="setup-status-title" className={className}>
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="setup-status-title">Setup status</h2>
          </CardTitle>
          <CardDescription>
            {missing.length
              ? "Ask whoever runs your server to finish setting these up."
              : "Everything the server needs is set up."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {missing.length ? (
            <ul className="space-y-2 text-sm">
              {missing.map((key) => (
                <li key={key} className="flex gap-2">
                  <CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden="true" />
                  {MISSING[key]}
                </li>
              ))}
            </ul>
          ) : (
            <p className="flex items-center gap-2 text-sm">
              <CircleCheck className="size-4 text-emerald-600" aria-hidden="true" />
              AI, email, texting, file storage and invite-only signup are all on.
            </p>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
