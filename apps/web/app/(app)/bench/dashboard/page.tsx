import { CircleAlert, Download } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/page-header";
import { RelativeTime } from "@/components/relative-time";
import { StatTile } from "@/components/tracker/stat-tile";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { BENCH_STATUS_LABELS, daysOnBenchLabel } from "@/lib/bench";
import { getSession, serverApi } from "@/lib/server-api";
import { PERIODS, parsePeriod, percent, type Dashboard } from "@/lib/tracker";
import type { BenchStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Bench dashboard" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description ? <CardDescription>{description}</CardDescription> : null}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function None() {
  return <p className="text-sm text-muted-foreground">Nothing in this period.</p>;
}

export default async function BenchDashboardPage({ searchParams }: { searchParams: SearchParams }) {
  const session = await getSession();
  if (!session) redirect("/login");
  if (!session.agency.bench_sales_enabled) redirect("/bench");

  const days = parsePeriod((await searchParams).days);
  const board = await serverApi<Dashboard>(`/bench/dashboard?days=${days}`);
  const statuses: BenchStatus[] = ["on_bench", "marketing", "submitted", "interviewing", "paused", "placed"];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Bench Sales"
        title="Bench dashboard"
        description={`The last ${days} days. Days are counted in UTC.`}
        actions={
          <>
            <nav aria-label="Period" className="flex rounded-md border p-0.5">
              {PERIODS.map((period) => (
                <Link
                  key={period}
                  href={`/bench/dashboard?days=${period}`}
                  aria-current={period === days ? "page" : undefined}
                  className={cn("rounded px-3 py-1 text-sm", period === days ? "bg-secondary font-medium" : "text-muted-foreground hover:text-foreground")}
                >
                  {period} days
                </Link>
              ))}
            </nav>
            <Button asChild variant="outline">
              <a href={`/api/v1/bench/dashboard.csv?days=${days}`} download>
                <Download aria-hidden="true" />
                Export CSV
              </a>
            </Button>
          </>
        }
      />

      <section aria-label="Headline numbers" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatTile
          label="On the bench"
          value={board.on_bench.toLocaleString("en-US")}
          detail={board.average_days !== null ? `Average ${board.average_days} days, longest ${board.longest_days}` : "No one yet"}
        />
        <StatTile label="Submissions" value={board.submissions.toLocaleString("en-US")} detail={`${board.submissions_per_day} a day`} />
        <StatTile
          label="Per consultant per day"
          value={board.submissions_per_consultant_per_day ?? "—"}
          detail="Submissions over consultants on the bench"
        />
        <StatTile label="Interview rate" value={percent(board.interview_rate)} detail={`${board.interviews} of ${board.submissions} reached interview`} />
        <StatTile label="Placement rate" value={percent(board.placement_rate)} detail={`${board.placements} placed`} />
        <StatTile label="Requirements found" value={board.requirements.toLocaleString("en-US")} detail={`${percent(board.c2c_share)} C2C`} />
      </section>

      {board.quiet.length ? (
        <section aria-labelledby="quiet-title" className="rounded-xl border border-amber-600/40 bg-amber-500/5 p-4">
          <h2 id="quiet-title" className="flex items-center gap-2 text-sm font-semibold">
            <CircleAlert className="size-4 text-amber-700 dark:text-amber-400" aria-hidden="true" />
            Alert: no submissions in the last 3 days ({board.quiet.length})
          </h2>
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm" aria-label="Consultants with no recent submissions">
            {board.quiet.map((row) => (
              <li key={row.id}>
                <Link href={`/bench/hotlists/${row.id}`} className="underline-offset-4 hover:underline">
                  {row.name}
                </Link>{" "}
                <span className="text-muted-foreground">({daysOnBenchLabel(row.days_on_bench)} on the bench)</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {board.follow_ups_due ? (
        <p className="text-sm">
          <Link href="/submissions?follow_up=true" className="underline underline-offset-4">
            {board.follow_ups_due} {board.follow_ups_due === 1 ? "submission has" : "submissions have"} had no vendor reply in 48 hours
          </Link>
        </p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="The bench" description="Counted as on the bench: on bench, marketing, submitted and interviewing.">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Consultants</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {statuses.map((status) => (
                <TableRow key={status}>
                  <TableCell>{BENCH_STATUS_LABELS[status]}</TableCell>
                  <TableCell className="text-right tabular-nums">{board.by_status[status] ?? 0}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Table className="mt-4">
            <TableHeader>
              <TableRow>
                <TableHead>Days on the bench</TableHead>
                <TableHead className="text-right">Consultants</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {Object.entries(board.aging).map(([label, count]) => (
                <TableRow key={label}>
                  <TableCell>{label}</TableCell>
                  <TableCell className="text-right tabular-nums">{count}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>

        <Section title="By marketing owner">
          {board.by_owner.length ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Owner</TableHead>
                  <TableHead className="text-right">Consultants</TableHead>
                  <TableHead className="text-right">Average days</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {board.by_owner.map((row) => (
                  <TableRow key={row.owner_id ?? "none"}>
                    <TableCell>{row.owner}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.consultants}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.average_days ?? "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <None />
          )}
        </Section>

        <Section title="Submissions per recruiter">
          {board.by_recruiter.length ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Recruiter</TableHead>
                  <TableHead className="text-right">Submissions</TableHead>
                  <TableHead className="text-right">Per day</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {board.by_recruiter.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell>{row.name}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.submissions}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.per_day}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <None />
          )}
        </Section>

        <Section title="Requirements per source" description="External requirements received in the period, and how many allow C2C.">
          {board.by_source.length ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source</TableHead>
                  <TableHead className="text-right">Requirements</TableHead>
                  <TableHead className="text-right">C2C</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {board.by_source.map((row) => (
                  <TableRow key={row.source}>
                    <TableCell>{row.source}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.requirements}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.c2c}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <None />
          )}
        </Section>

        <Section title="Per day">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Day</TableHead>
                <TableHead className="text-right">Requirements</TableHead>
                <TableHead className="text-right">C2C</TableHead>
                <TableHead className="text-right">Submissions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {board.by_day.map((row) => (
                <TableRow key={row.day}>
                  <TableCell>{new Date(`${row.day}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" })}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.requirements}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.c2c}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.submissions}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>

        <Section title="Vendors" description="For submissions sent in the period: how many the vendor replied to, interviews and placements.">
          {board.vendors.length ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Vendor</TableHead>
                  <TableHead className="text-right">Sent</TableHead>
                  <TableHead className="text-right">Reply rate</TableHead>
                  <TableHead className="text-right">Interviews</TableHead>
                  <TableHead className="text-right">Placed</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {board.vendors.map((row) => (
                  <TableRow key={row.vendor_id}>
                    <TableCell>{row.company}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.sent}</TableCell>
                    <TableCell className="text-right tabular-nums">{percent(row.response_rate)}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.interviews}</TableCell>
                    <TableCell className="text-right tabular-nums">{row.placements}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <None />
          )}
        </Section>
      </div>

      <Section title="Consultants" description="Everyone on the bench, longest wait first, with this period's submissions.">
        {board.consultants.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Consultant</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Owner</TableHead>
                <TableHead className="text-right">Days on bench</TableHead>
                <TableHead className="text-right">Submissions</TableHead>
                <TableHead className="text-right">Interviews</TableHead>
                <TableHead>Last submitted</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {board.consultants.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>
                    <Link href={`/bench/hotlists/${row.id}`} className="underline-offset-4 hover:underline">
                      {row.name}
                    </Link>
                  </TableCell>
                  <TableCell>{BENCH_STATUS_LABELS[row.bench_status]}</TableCell>
                  <TableCell>{row.owner ?? "—"}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.days_on_bench ?? "—"}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.submissions}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.interviews}</TableCell>
                  <TableCell>{row.last_submitted_at ? <RelativeTime value={row.last_submitted_at} /> : "Never"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <p className="text-sm text-muted-foreground">No one is on the bench.</p>
        )}
      </Section>
    </div>
  );
}
