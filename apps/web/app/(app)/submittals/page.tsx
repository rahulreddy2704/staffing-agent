import { FileCheck } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { SubmittalQueue } from "@/components/submittals/submittal-queue";
import { serverApi } from "@/lib/server-api";
import { QUEUE_TABS, parseQueueFilter, type SubmittalList } from "@/lib/submittals";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Submittals" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default async function SubmittalsPage({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const tab = parseQueueFilter(params.status);
  const open = typeof params.open === "string" ? params.open : null;
  const list = await serverApi<SubmittalList>(`/submittals?status=${tab}`);

  return (
    <div className="space-y-6">
      <PageHeader title="Submittals" description="Review and approve candidates before they go to a client. Nothing is sent until it's approved." />
      <nav aria-label="Submittal views" className="flex flex-wrap gap-2">
        {QUEUE_TABS.map((item) => (
          <Link
            key={item.value}
            href={item.value === "pending" ? "/submittals" : `/submittals?status=${item.value}`}
            aria-current={item.value === tab ? "page" : undefined}
            className={cn(
              "rounded-full border px-3 py-1 text-sm",
              item.value === tab ? "border-primary bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
            {item.value === "pending" ? ` (${list.pending})` : null}
          </Link>
        ))}
      </nav>
      {list.items.length ? (
        <SubmittalQueue items={list.items} initialOpen={open} />
      ) : (
        <EmptyState
          icon={FileCheck}
          title={tab === "pending" ? "Nothing waiting for approval" : "No submittals yet"}
          description="Make a submittal from a candidate on a client job's Matches tab. It waits here until an owner, an admin or the job's recruiter approves it."
        />
      )}
    </div>
  );
}
