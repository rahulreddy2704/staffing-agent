import { Download, Send } from "lucide-react";
import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { SubmissionBoard } from "@/components/tracker/submission-board";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { getSession, serverApi } from "@/lib/server-api";
import { BOARD_COLUMNS, boardQuery, parseBoardFilters, type Board } from "@/lib/tracker";
import type { ListResponse, User } from "@/lib/types";

export const metadata: Metadata = { title: "Submissions" };

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

export default async function SubmissionsPage({ searchParams }: { searchParams: SearchParams }) {
  const session = await getSession();
  if (!session) redirect("/login");
  if (!session.agency.bench_sales_enabled) redirect("/bench");

  const filters = parseBoardFilters(await searchParams);
  const query = boardQuery(filters);
  const [board, team] = await Promise.all([serverApi<Board>(`/submissions?${query}`), serverApi<ListResponse<User>>("/users")]);
  const active = team.items.filter((user) => user.is_active);
  const shown = BOARD_COLUMNS.reduce((sum, column) => sum + (board.counts[column.status] ?? 0), 0);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Bench Sales"
        title="Submissions"
        description="Every consultant you've put forward, by stage. A submission with no vendor reply in 48 hours asks for a follow-up."
        actions={
          <Button asChild variant="outline">
            <a href={`/api/v1/submissions/export.csv?${query}`} download>
              <Download aria-hidden="true" />
              Export CSV
            </a>
          </Button>
        }
      />
      <Card>
        <CardContent className="gap-5">
          <form method="get" className="flex flex-wrap items-end gap-3" aria-label="Filter submissions">
            <div className="space-y-1.5">
              <Label htmlFor="board-recruiter">Recruiter</Label>
              <NativeSelect id="board-recruiter" name="recruiter" defaultValue={filters.recruiter}>
                <NativeSelectOption value="">Everyone</NativeSelectOption>
                <NativeSelectOption value="me">Mine</NativeSelectOption>
                {active.map((user) => (
                  <NativeSelectOption key={user.id} value={user.id}>
                    {user.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <div className="min-w-48 flex-1 space-y-1.5">
              <Label htmlFor="board-q">Search</Label>
              <Input id="board-q" name="q" defaultValue={filters.q} placeholder="Consultant, requirement or end client" maxLength={200} />
            </div>
            <label className="flex items-center gap-2 pb-2 text-sm">
              <input type="checkbox" name="follow_up" value="true" defaultChecked={filters.followUp} className="size-4" />
              No reply in 48 hours ({board.follow_ups_due})
            </label>
            <Button type="submit" variant="outline">
              Show
            </Button>
          </form>
          {shown ? (
            <>
              {board.total > board.items.length ? (
                <p className="text-sm text-muted-foreground" role="note">
                  Showing the {board.items.length} most recent of {board.total}. Filter by recruiter or search to see the rest, or export the CSV.
                </p>
              ) : null}
              <SubmissionBoard items={board.items} counts={board.counts} />
            </>
          ) : (
            <EmptyState icon={Send} title="Nothing submitted yet" description="Apply a consultant from a requirement's Bench matches or a hotlist, and it shows up here." />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
