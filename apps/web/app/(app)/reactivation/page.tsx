import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { ReactivationView } from "@/components/reactivation/reactivation-view";
export const metadata: Metadata = { title: "Reactivation" };
export default function Page() { return <div className="space-y-6"><PageHeader title="Candidate reactivation" description="Review eligible former candidates, respect contact preferences and confirm each campaign before sending." /><ReactivationView /></div>; }
