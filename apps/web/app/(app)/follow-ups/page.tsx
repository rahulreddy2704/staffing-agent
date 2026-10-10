import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { FollowUpsView } from "@/components/nudges/follow-ups-view";
import { PageHeader } from "@/components/page-header";
import { canManageOutreach } from "@/lib/outreach";
import { getSession } from "@/lib/server-api";

export const metadata: Metadata = { title: "Follow-ups" };

export default async function FollowUpsPage() {
  const session = await getSession();
  if (!session) redirect("/login");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Follow-ups"
        description={
          <>
            Reminders and flags from your follow-up rules. Change the rules in{" "}
            <Link href="/settings/follow-ups" className="underline underline-offset-4">
              Settings
            </Link>
            .
          </>
        }
      />
      <FollowUpsView isAdmin={canManageOutreach(session.user.role)} />
    </div>
  );
}
