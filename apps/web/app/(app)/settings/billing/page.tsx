import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { BillingPage } from "@/components/settings/billing-page";
export const metadata: Metadata = { title: "Billing" };
export default function Page() { return <div className="space-y-6"><PageHeader eyebrow="Settings" title="Billing" description="Review the agency plan, seats and monthly usage." /><BillingPage /></div>; }
