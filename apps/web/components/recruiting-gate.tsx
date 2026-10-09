import { Lock } from "lucide-react";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { canUseRecruiting } from "@/lib/access";
import { getSession } from "@/lib/server-api";

/** Wraps the Recruitment pages (Jobs, Inbox, Submittals) so a typed URL doesn't open them. */
export async function RecruitingGate({ children }: { children: ReactNode }) {
  const session = await getSession();
  if (!session) redirect("/login");
  if (canUseRecruiting(session.user, session.agency)) return children;

  const roleBlocked = session.user.role === "bench_sales";
  return (
    <EmptyState
      icon={Lock}
      title={roleBlocked ? "Not available for your role" : "Recruitment is turned off"}
      description={
        roleBlocked
          ? "This page is part of the recruiting features. Your role works from the Bench Sales pages."
          : "Jobs, the inbox and submittals are switched off for this agency. An owner or admin can turn Recruitment on in Settings → Team."
      }
    />
  );
}
