import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { GetStartedCard } from "@/components/dashboard/get-started-card";
import { RecentActivityList, RecentActivitySkeleton } from "@/components/dashboard/recent-activity";
import { SetupStatusCard } from "@/components/dashboard/setup-status-card";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { firstName } from "@/lib/format";
import { getSession } from "@/lib/server-api";

export const metadata: Metadata = { title: "Dashboard" };

export default async function DashboardPage() {
  // Shares the layout's /auth/me call (React cache), so this adds no extra request.
  const session = await getSession();
  if (!session) redirect("/login");

  const { user, agency } = session;
  const name = firstName(user.name);
  const canInvite = user.role === "owner" || user.role === "admin";

  return (
    <div className="space-y-8">
      <PageHeader
        title={name ? `Welcome, ${name}` : "Welcome"}
        description={`Here's what's happening at ${agency.name}.`}
      />
      <div className="grid items-start gap-6 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-3">
          <GetStartedCard canInvite={canInvite} benchSales={agency.bench_sales_enabled} />
          {user.role === "owner" ? <SetupStatusCard /> : null}
        </div>
        <section aria-labelledby="recent-activity-title" className="lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>
                <h2 id="recent-activity-title">Recent activity</h2>
              </CardTitle>
              <CardDescription>The latest actions in your workspace.</CardDescription>
            </CardHeader>
            <CardContent>
              <Suspense fallback={<RecentActivitySkeleton />}>
                <RecentActivityList limit={10} />
              </Suspense>
            </CardContent>
          </Card>
        </section>
      </div>
    </div>
  );
}
