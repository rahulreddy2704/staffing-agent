import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { PageHeader } from "@/components/page-header";
import { BrandingForm } from "@/components/settings/branding-form";
import { getSession } from "@/lib/server-api";
export const metadata: Metadata = { title: "Agency profile" };
export default async function Page() { const session = await getSession(); if (!session) redirect("/login"); return <div className="space-y-6"><PageHeader eyebrow="Settings" title="Agency profile" description="Set the name and style used on your exported agency documents." /><BrandingForm canManage={session.user.role === "owner" || session.user.role === "admin"} /></div>; }
