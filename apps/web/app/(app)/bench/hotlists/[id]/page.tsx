import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache } from "react";

import { PathTrail } from "@/components/path-trail";
import { HotlistView } from "@/components/hotlists/hotlist-view";
import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { BENCH_STATUS_LABELS, TAX_TERM_LABELS, daysOnBenchLabel, targetRate } from "@/lib/bench";
import { formatLocation, workAuthorizationLabel } from "@/lib/candidates";
import type { Hotlist } from "@/lib/hotlists";
import { ServerApiError, serverApi } from "@/lib/server-api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Params = Promise<{ id: string }>;

// cache(): generateMetadata and the page share one request.
const loadHotlist = cache(async (id: string): Promise<Hotlist> => {
  if (!UUID.test(id)) notFound();
  try {
    return await serverApi<Hotlist>(`/candidates/${id}/hotlist?status=new&limit=100`);
  } catch (error) {
    if (error instanceof ServerApiError && error.status === 404) notFound();
    throw error;
  }
});

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { id } = await params;
  return { title: `${(await loadHotlist(id)).consultant.full_name}'s hotlist` };
}

export default async function ConsultantHotlistPage({ params }: { params: Params }) {
  const { id } = await params;
  const hotlist = await loadHotlist(id);
  const { consultant } = hotlist;
  const terms = consultant.tax_terms_ok.map((term) => TAX_TERM_LABELS[term]).join("/");
  const facts = [
    consultant.title,
    consultant.remote_only ? "Remote only" : formatLocation({ ...consultant, country: null }),
    workAuthorizationLabel(consultant.work_authorization),
    terms || null,
    targetRate(consultant),
    consultant.bench_status ? `${BENCH_STATUS_LABELS[consultant.bench_status]} · ${daysOnBenchLabel(consultant.days_on_bench)}` : null,
    consultant.marketing_owner ? `Owner: ${consultant.marketing_owner.name}` : null,
  ].filter(Boolean);

  return (
    <div className="space-y-6">
      <PathTrail
        trail={[
          { label: "Bench", href: "/bench" },
          { label: "Hotlists", href: "/bench/hotlists" },
          { label: consultant.full_name },
        ]}
      />
      <PageHeader
        back
        eyebrow="Hotlist"
        title={consultant.full_name}
        description={facts.join(" · ")}
        actions={
          <Link href={`/candidates/${consultant.id}`} className="text-sm underline underline-offset-4">
            Open profile
          </Link>
        }
      />
      <Card>
        <CardContent>
          <HotlistView initial={hotlist} />
        </CardContent>
      </Card>
    </div>
  );
}
