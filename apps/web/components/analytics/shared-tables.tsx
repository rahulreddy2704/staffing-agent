import { Bar, None, Sparkline } from "@/components/analytics/parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CHANNEL_LABELS, duration, percent, shortDay, type RateRow, type Stage, type TimeToSubmit, type WorkDoneRow } from "@/lib/analytics";

/** The seven stages as bars, with each stage's share of the one before it. */
export function FunnelBars({ stages }: { stages: Stage[] }) {
  const max = Math.max(1, ...stages.map((stage) => stage.count));
  return (
    <>
      <ol aria-label="Funnel stages" className="space-y-3">
        {stages.map((stage) => (
          <li key={stage.key} className="grid grid-cols-[6.5rem_1fr_9rem] items-center gap-3 text-sm">
            <span>{stage.label}</span>
            <Bar value={stage.count} max={max} />
            <span className="text-right tabular-nums">
              <span className="font-medium">{stage.count.toLocaleString("en-US")}</span>
              <span className="ml-2 text-xs text-muted-foreground">{stage.of_previous === null || stage.of_previous > 1 ? "" : `${percent(stage.of_previous)} of previous`}</span>
            </span>
          </li>
        ))}
      </ol>
      <p className="mt-4 text-xs text-muted-foreground">
        Each stage counts the candidate and job pairs with an event in this range, not a cohort followed through the stages, so a stage can be larger than the one before it (and then shows no share).
      </p>
    </>
  );
}

/** Median time to submit by week: a bar chart, then the numbers behind it. */
export function TimeToSubmitTrend({ data }: { data: TimeToSubmit }) {
  if (!data.count) return <None>No submittals went out in this range.</None>;
  return (
    <div className="space-y-4">
      <Sparkline
        label="Median time to submit by week"
        points={data.weekly.map((week) => ({
          label: week.week,
          value: week.median_seconds,
          title: `Week of ${shortDay(week.week)}: ${week.submittals} submittals, median ${duration(week.median_seconds)}`,
        }))}
      />
      <div className="max-h-64 overflow-y-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Week of</TableHead>
              <TableHead className="text-right">Submittals</TableHead>
              <TableHead className="text-right">Median</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.weekly.map((week) => (
              <TableRow key={week.week}>
                <TableCell>{shortDay(week.week)}</TableCell>
                <TableCell className="text-right tabular-nums">{week.submittals}</TableCell>
                <TableCell className="text-right tabular-nums">{duration(week.median_seconds)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}

/** Contacted, replied and the rate, one row per channel or template. */
export function RateTable({ rows, first }: { rows: RateRow[]; first: string }) {
  if (!rows.some((row) => row.contacted)) return <None>Nothing was sent in this range.</None>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{first}</TableHead>
          <TableHead className="text-right">Contacted</TableHead>
          <TableHead className="text-right">Replied</TableHead>
          <TableHead className="w-40 text-right">Response rate</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.key}>
            <TableCell>
              {row.label}
              {row.channel && first === "Template" ? <span className="ml-2 text-xs text-muted-foreground">{CHANNEL_LABELS[row.channel] ?? row.channel}</span> : null}
            </TableCell>
            <TableCell className="text-right tabular-nums">{row.contacted}</TableCell>
            <TableCell className="text-right tabular-nums">{row.replied}</TableCell>
            <TableCell>
              <div className="flex items-center justify-end gap-2">
                <div className="w-16">
                  <Bar value={row.rate ?? 0} max={1} />
                </div>
                <span className="w-10 text-right tabular-nums">{percent(row.rate)}</span>
              </div>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** What each person did, from the actions they logged. */
export function WorkDoneTable({ rows }: { rows: WorkDoneRow[] }) {
  if (!rows.length) return <None>No logged actions in this range.</None>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Person</TableHead>
          <TableHead className="text-right">Messages queued</TableHead>
          <TableHead className="text-right">Matches reviewed</TableHead>
          <TableHead className="text-right">Submittals made</TableHead>
          <TableHead className="text-right">Submittals approved</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.user_id}>
            <TableCell>{row.name}</TableCell>
            <TableCell className="text-right tabular-nums">{row.messages}</TableCell>
            <TableCell className="text-right tabular-nums">{row.matches_reviewed}</TableCell>
            <TableCell className="text-right tabular-nums">{row.submittals_made}</TableCell>
            <TableCell className="text-right tabular-nums">{row.submittals_approved}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
