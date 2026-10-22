import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { PageHeader } from "@/components/page-header";
import { AtsConnections } from "@/components/settings/ats-connections";
import { getSession } from "@/lib/server-api";
export const metadata: Metadata = { title: "ATS" };
export default async function Page() { const session = await getSession(); if (!session) redirect("/login"); return <div className="space-y-6"><PageHeader eyebrow="Settings" title="ATS" description="Configure connections, run synchronization and inspect recent results." /><AtsConnections canManage={session.user.role === "owner" || session.user.role === "admin"} /></div>; }
