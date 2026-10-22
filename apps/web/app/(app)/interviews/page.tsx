import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { InterviewsView } from "@/components/scheduling/interviews-view";
export const metadata: Metadata = { title: "Interviews" };
export default function Page() { return <div className="space-y-6"><PageHeader title="Interviews" description="Offer client times, manage bookings and record interview outcomes." /><InterviewsView /></div>; }
