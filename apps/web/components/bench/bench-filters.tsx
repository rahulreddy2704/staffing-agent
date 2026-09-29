import { Search } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { BENCH_STATUS_LABELS, TAX_TERM_LABELS, benchHref, hasBenchFilters, type BenchFilters } from "@/lib/bench";
import { WORK_AUTHORIZATION_LABELS } from "@/lib/candidates";
import type { BenchStatus, User } from "@/lib/types";
import { cn } from "@/lib/utils";

const BADGE_VARIANTS: Record<BenchStatus, "secondary" | "outline" | "default"> = {
  on_bench: "secondary",
  marketing: "secondary",
  submitted: "outline",
  interviewing: "outline",
  placed: "default",
  paused: "outline",
};

export function BenchStatusBadge({ status }: { status: BenchStatus }) {
  return <Badge variant={BADGE_VARIANTS[status]}>{BENCH_STATUS_LABELS[status]}</Badge>;
}

/** Status tabs with counts; each keeps the other filters. */
export function BenchStatusTabs({ filters, counts }: { filters: BenchFilters; counts: Record<BenchStatus, number> }) {
  const all = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const tabs = [{ value: "", label: "All", count: all }, ...Object.entries(BENCH_STATUS_LABELS).map(([value, label]) => ({ value, label, count: counts[value as BenchStatus] ?? 0 }))];
  return (
    <nav aria-label="Bench status" className="flex flex-wrap gap-1">
      {tabs.map((tab) => {
        const active = filters.status === tab.value;
        return (
          <Link
            key={tab.value || "all"}
            href={benchHref(filters, { status: tab.value })}
            aria-current={active ? "page" : undefined}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              active ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {tab.label}
            <span className="ml-1.5 text-xs text-muted-foreground tabular-nums">{tab.count}</span>
          </Link>
        );
      })}
    </nav>
  );
}

/** A plain GET form: the URL holds the filters, so a view can be shared or bookmarked. */
export function BenchFiltersForm({ filters, team }: { filters: BenchFilters; team: User[] }) {
  return (
    <form method="get" action="/bench" role="search" aria-label="Filter the bench" className="space-y-3">
      {filters.status ? <input type="hidden" name="status" value={filters.status} /> : null}
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative min-w-0 flex-1">
          <Label htmlFor="bench-q" className="sr-only">
            Keywords
          </Label>
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input id="bench-q" name="q" type="search" defaultValue={filters.q} placeholder="Name, title or skill" maxLength={200} className="pl-8" />
        </div>
        <Button type="submit">Search</Button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="space-y-1.5">
          <Label htmlFor="bench-visa">Visa</Label>
          <NativeSelect id="bench-visa" name="visa" defaultValue={filters.visa} className="w-full">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(WORK_AUTHORIZATION_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="bench-owner">Owner</Label>
          <NativeSelect id="bench-owner" name="owner" defaultValue={filters.owner} className="w-full">
            <NativeSelectOption value="">Anyone</NativeSelectOption>
            <NativeSelectOption value="me">Me</NativeSelectOption>
            <NativeSelectOption value="unassigned">Unassigned</NativeSelectOption>
            {team.map((user) => (
              <NativeSelectOption key={user.id} value={user.id}>
                {user.name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="bench-tax">Tax terms</Label>
          <NativeSelect id="bench-tax" name="tax_term" defaultValue={filters.taxTerm} className="w-full">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(TAX_TERM_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label} OK
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="bench-min-days">Min. days on bench</Label>
          <Input id="bench-min-days" name="min_days" type="number" min={0} max={3650} defaultValue={filters.minDays} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="bench-sort">Sort</Label>
          <NativeSelect id="bench-sort" name="sort" defaultValue={filters.sort} className="w-full">
            <NativeSelectOption value="">Longest on bench</NativeSelectOption>
            <NativeSelectOption value="name">Name</NativeSelectOption>
            <NativeSelectOption value="updated">Recently updated</NativeSelectOption>
          </NativeSelect>
        </div>
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <input type="checkbox" name="remote_only" value="true" defaultChecked={filters.remoteOnly} className="size-4 accent-primary" />
          Remote only
        </label>
      </div>
      <div className="flex items-center gap-2">
        <Button type="submit" variant="outline" size="sm">
          Apply filters
        </Button>
        {hasBenchFilters(filters) ? (
          <Button asChild variant="ghost" size="sm">
            <Link href="/bench">Clear all</Link>
          </Button>
        ) : null}
      </div>
    </form>
  );
}
