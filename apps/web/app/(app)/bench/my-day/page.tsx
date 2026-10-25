import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";

import { DailyTargetForm } from "@/components/bench/daily-target-form";
import { PageHeader } from "@/components/page-header";
import { RelativeTime } from "@/components/relative-time";
import { StatTile } from "@/components/tracker/stat-tile";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getSession, serverApi } from "@/lib/server-api";
import type { MyDay } from "@/lib/my-day";

export const metadata: Metadata = { title: "My day" };

export default async function MyDayPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  if (!session.agency.bench_sales_enabled) redirect("/bench");
  const canSetTarget = session.user.role === "owner" || session.user.role === "admin";

  const day = await serverApi<MyDay>("/bench/my-day");

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Bench Sales"
        title="My day"
        description="Work through these in order: replies first, then new matches, then follow-ups."
      />

      <section aria-label="Today at a glance" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label="New matches for my consultants"
          value={day.new_matches.count}
          detail={`${day.new_matches.high_score} scored ${75} or higher`}
        />
        <StatTile
          label="Consultants waiting on my reply"
          value={day.waiting_replies.count}
          detail={day.waiting_replies.oldest_at ? <>Oldest: <RelativeTime value={day.waiting_replies.oldest_at} /></> : "None waiting"}
        />
        <StatTile label="Vendors with no reply in 48 h" value={day.quiet_vendors.count} detail="Follow up today" />
        <StatTile
          label="Submissions today"
          value={`${day.submitted_today} of ${day.target}`}
          detail={canSetTarget ? "Your daily target" : "Every submit is clicked by you"}
        />
      </section>

      <Card>
        <CardHeader>
          <CardTitle>Consultants waiting on my reply</CardTitle>
          <CardDescription>Answer these first. Their replies are in the inbox.</CardDescription>
        </CardHeader>
        <CardContent>
          {day.waiting_replies.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nobody is waiting on you.</p>
          ) : (
            <ul className="divide-y">
              {day.waiting_replies.items.map((item) => (
                <li key={item.thread_id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <span className="font-medium">{item.candidate_name}</span>
                  <span className="text-muted-foreground">
                    {item.last_inbound_at ? <>Replied <RelativeTime value={item.last_inbound_at} /></> : null}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <Link href="/inbox" className="mt-3 inline-block text-sm underline">
            Open the inbox
          </Link>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>New matches for my consultants</CardTitle>
          <CardDescription>Ranked against open requirements. Scored {75} or higher is the bar to act on first.</CardDescription>
        </CardHeader>
        <CardContent>
          {day.new_matches.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">No new matches right now.</p>
          ) : (
            <ul className="divide-y">
              {day.new_matches.items.map((item, index) => (
                <li key={`${item.candidate_id}-${index}`} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <span>
                    <span className="font-medium">{item.candidate_name}</span>
                    <span className="text-muted-foreground"> · {item.job_title ?? "Requirement"}</span>
                  </span>
                  <span className="font-semibold tabular-nums">{item.score}</span>
                </li>
              ))}
            </ul>
          )}
          <Link href="/bench/hotlists" className="mt-3 inline-block text-sm underline">
            Open hotlists
          </Link>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Vendors with no reply in 48 hours</CardTitle>
          <CardDescription>Sent by you. Follow up on each one from its submission.</CardDescription>
        </CardHeader>
        <CardContent>
          {day.quiet_vendors.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">Every vendor has answered in time.</p>
          ) : (
            <ul className="divide-y">
              {day.quiet_vendors.items.map((item) => (
                <li key={item.submission_id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <span>
                    <span className="font-medium">{item.candidate_name}</span>
                    <span className="text-muted-foreground"> · {item.end_client ?? "End client not stated"}</span>
                  </span>
                  <span className="text-muted-foreground">
                    {item.applied_at ? <>Sent <RelativeTime value={item.applied_at} /></> : null}
                  </span>
                </li>
              ))}
            </ul>
          )}
          <Link href="/submissions" className="mt-3 inline-block text-sm underline">
            Open submissions
          </Link>
        </CardContent>
      </Card>

      {canSetTarget ? (
        <Card>
          <CardHeader>
            <CardTitle>Daily target</CardTitle>
            <CardDescription>How many submissions the agency aims for each day (UTC day).</CardDescription>
          </CardHeader>
          <CardContent>
            <DailyTargetForm target={day.target} />
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
