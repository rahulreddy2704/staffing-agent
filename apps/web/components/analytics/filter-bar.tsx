import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { lastDays, pageHref, type Filters, type Options } from "@/lib/analytics";
import { cn } from "@/lib/utils";

const PRESETS = [7, 30, 90] as const;

function jobLabel(job: { title: string | null; client: string | null }): string {
  const title = job.title ?? "Untitled job";
  return job.client ? `${title} (${job.client})` : title;
}

/**
 * The date range, recruiter, client and job. A plain GET form, so the page is the state and a link
 * to it can be shared. `range` is what the API is using now (its default is the last 30 days).
 */
export function FilterBar({
  filters,
  options,
  range,
  showRecruiter,
  now,
}: {
  filters: Filters;
  options: Options;
  range: { start: string; end: string };
  showRecruiter: boolean;
  now: number;
}) {
  const active = (days: number) => {
    const preset = lastDays(days, now);
    return preset.from === range.start && preset.to === range.end;
  };
  return (
    <Card>
      <CardContent className="gap-4">
        <form method="get" aria-label="Filter analytics" className="flex flex-wrap items-end gap-3">
          {filters.view === "me" ? <input type="hidden" name="view" value="me" /> : null}
          {!showRecruiter && filters.recruiter ? <input type="hidden" name="recruiter" value={filters.recruiter} /> : null}
          <div className="space-y-1.5">
            <Label htmlFor="analytics-from">From</Label>
            <Input id="analytics-from" name="from" type="date" defaultValue={range.start} required className="w-40" />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="analytics-to">To</Label>
            <Input id="analytics-to" name="to" type="date" defaultValue={range.end} required className="w-40" />
          </div>
          {showRecruiter ? (
            <div className="space-y-1.5">
              <Label htmlFor="analytics-recruiter">Recruiter</Label>
              <NativeSelect id="analytics-recruiter" name="recruiter" defaultValue={filters.recruiter}>
                <NativeSelectOption value="">Everyone</NativeSelectOption>
                {options.recruiters.map((person) => (
                  <NativeSelectOption key={person.id} value={person.id}>
                    {person.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
          ) : null}
          <div className="space-y-1.5">
            <Label htmlFor="analytics-client">Client</Label>
            <NativeSelect id="analytics-client" name="client" defaultValue={filters.client}>
              <NativeSelectOption value="">All clients</NativeSelectOption>
              {options.clients.map((client) => (
                <NativeSelectOption key={client.id} value={client.id}>
                  {client.name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="analytics-job">Job</Label>
            <NativeSelect id="analytics-job" name="job" defaultValue={filters.job} className="max-w-64">
              <NativeSelectOption value="">All jobs</NativeSelectOption>
              {options.jobs.map((job) => (
                <NativeSelectOption key={job.id} value={job.id}>
                  {jobLabel(job)}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
          <Button type="submit" variant="outline">
            Apply filters
          </Button>
        </form>
        <nav aria-label="Date range presets" className="flex flex-wrap items-center gap-2 text-sm">
          {PRESETS.map((days) => (
            <Link
              key={days}
              href={pageHref(filters, lastDays(days, now))}
              aria-current={active(days) ? "page" : undefined}
              className={cn("rounded-full border px-3 py-1", active(days) ? "border-primary bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}
            >
              Last {days} days
            </Link>
          ))}
          <Link href={pageHref({ ...filters, from: "", to: "", recruiter: "", client: "", job: "" })} className="px-2 text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
            Clear filters
          </Link>
        </nav>
      </CardContent>
    </Card>
  );
}
