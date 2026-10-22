import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { serverApi } from "@/lib/server-api";
export const metadata: Metadata = { title: "Setup" };
interface Progress { completed: number; total: number; percent: number; items: { id: string; title: string; description: string; completed: boolean; metric: number }[] }
export default async function Page() {
  const progress = await serverApi<Progress>("/onboarding");
  const links: Record<string, string> = { invite_team: "/settings/team", add_candidates: "/candidates", create_job: "/jobs/new", run_match: "/jobs", create_submittal: "/submittals" };
  return <div className="space-y-6"><PageHeader title="Get started" description={`${progress.completed} of ${progress.total} setup steps complete.`} /><ul className="space-y-3">{progress.items.map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4"><span><strong>{item.completed ? "✓ " : ""}{item.title}</strong><p className="text-sm text-muted-foreground">{item.description} · Current: {item.metric}</p></span>{!item.completed && links[item.id] && <a className="underline" href={links[item.id]}>Continue</a>}</li>)}</ul></div>;
}
