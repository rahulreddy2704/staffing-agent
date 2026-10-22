import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { PageHeader } from "@/components/page-header";
import { CalendarSettings } from "@/components/scheduling/calendar-settings";
import { canManageOutreach } from "@/lib/outreach";
import { getSession } from "@/lib/server-api";
export const metadata: Metadata = { title: "Calendar" };
export default async function Page({ searchParams }: { searchParams: Promise<{ error?: string; connected?: string }> }) {
  const session = await getSession();
  if (!session) redirect("/login");
  const query = await searchParams;
  return <div className="space-y-6"><PageHeader eyebrow="Settings" title="Calendar" description="Connect your calendar and configure interview invitations and reminders." /><CalendarSettings canManage={canManageOutreach(session.user.role)} callbackError={query.error} connected={Boolean(query.connected)} /></div>;
}
