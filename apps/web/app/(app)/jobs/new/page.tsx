import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { IntakeAddressCard } from "@/components/jobs/intake-address-card";
import { NewJob } from "@/components/jobs/new-job";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { getSession, serverApi } from "@/lib/server-api";
import type { Client, IntakeAddress, ListResponse, User } from "@/lib/types";

export const metadata: Metadata = { title: "New job order" };

export default async function NewJobPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  const [clients, team, intake] = await Promise.all([
    serverApi<ListResponse<Client>>("/clients?limit=500"),
    serverApi<ListResponse<User>>("/users"),
    serverApi<IntakeAddress>("/intake-address"),
  ]);
  const canRotate = session.user.role === "owner" || session.user.role === "admin";

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Jobs"
        title="New job order"
        description="The clock for time-to-submit starts when the job order arrives."
      />
      <div className="grid items-start gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardContent>
            <NewJob clients={clients.items} team={team.items} />
          </CardContent>
        </Card>
        <div className="lg:col-span-2">
          <IntakeAddressCard initial={intake} canRotate={canRotate} />
        </div>
      </div>
    </div>
  );
}
