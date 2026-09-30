import { Search } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { WORK_AUTHORIZATION_LABELS } from "@/lib/candidates";
import { REMOTE_LABELS } from "@/lib/jobs";
import {
  C2C_MODE_LABELS,
  POSTED_WITHIN,
  hasRequirementFilters,
  requirementsHref,
  type C2CMode,
  type RequirementFilters,
  type SourceRef,
  type VendorRef,
} from "@/lib/requirements";
import { cn } from "@/lib/utils";

/** C2C only (the default), C2C or not stated, or everything. Each keeps the other filters. */
export function C2CTabs({ filters }: { filters: RequirementFilters }) {
  return (
    <nav aria-label="Tax terms" className="flex flex-wrap gap-1">
      {(Object.keys(C2C_MODE_LABELS) as C2CMode[]).map((mode) => {
        const active = filters.c2c === mode;
        return (
          <Link
            key={mode}
            href={requirementsHref(filters, { c2c: mode })}
            aria-current={active ? "page" : undefined}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              active ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {C2C_MODE_LABELS[mode]}
          </Link>
        );
      })}
    </nav>
  );
}

/** A plain GET form: the URL holds the filters, so a view can be shared or bookmarked. */
export function RequirementFiltersForm({ filters, vendors, sources }: { filters: RequirementFilters; vendors: VendorRef[]; sources: SourceRef[] }) {
  return (
    <form method="get" action="/requirements" role="search" aria-label="Filter requirements" className="space-y-3">
      {filters.c2c !== "only" ? <input type="hidden" name="c2c" value={filters.c2c} /> : null}
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative min-w-0 flex-1">
          <Label htmlFor="req-q" className="sr-only">
            Keywords
          </Label>
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input id="req-q" name="q" type="search" defaultValue={filters.q} placeholder="Title, skill, client or description" maxLength={200} className="pl-8" />
        </div>
        <Button type="submit">Search</Button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-7">
        <div className="space-y-1.5 lg:col-span-2">
          <Label htmlFor="req-skills">Skills</Label>
          <Input id="req-skills" name="skills" defaultValue={filters.skills} placeholder="Java, AWS" maxLength={300} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="req-visa">Accepts visa</Label>
          <NativeSelect id="req-visa" name="visa" defaultValue={filters.visa} className="w-full">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(WORK_AUTHORIZATION_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="req-rate">Min. rate ($/hr)</Label>
          <Input id="req-rate" name="rate_min" type="number" min={0} max={9999} defaultValue={filters.rateMin} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="req-location">Location</Label>
          <Input id="req-location" name="location" defaultValue={filters.location} placeholder="City or state" maxLength={100} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="req-remote">Work type</Label>
          <NativeSelect id="req-remote" name="remote" defaultValue={filters.remote} className="w-full">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(REMOTE_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="req-posted">Posted</Label>
          <NativeSelect id="req-posted" name="posted_within_days" defaultValue={filters.postedWithin} className="w-full">
            <NativeSelectOption value="">Any time</NativeSelectOption>
            {POSTED_WITHIN.map((days) => (
              <NativeSelectOption key={days} value={String(days)}>
                {days === 1 ? "Last 24 hours" : `Last ${days} days`}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        {vendors.length ? (
          <div className="space-y-1.5">
            <Label htmlFor="req-vendor">Vendor</Label>
            <NativeSelect id="req-vendor" name="vendor_id" defaultValue={filters.vendorId} className="w-56">
              <NativeSelectOption value="">Any vendor</NativeSelectOption>
              {vendors.map((vendor) => (
                <NativeSelectOption key={vendor.id} value={vendor.id}>
                  {vendor.company}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
        ) : null}
        {sources.length ? (
          <div className="space-y-1.5">
            <Label htmlFor="req-source">Source</Label>
            <NativeSelect id="req-source" name="source_id" defaultValue={filters.sourceId} className="w-56">
              <NativeSelectOption value="">Any source</NativeSelectOption>
              {sources.map((source) => (
                <NativeSelectOption key={source.id} value={source.id}>
                  {source.name}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
        ) : null}
        <label className="flex items-center gap-2 pb-2 text-sm">
          <input type="checkbox" name="include_expired" value="true" defaultChecked={filters.includeExpired} className="size-4 accent-primary" />
          Include expired and closed
        </label>
      </div>
      <div className="flex items-center gap-2">
        <Button type="submit" variant="outline" size="sm">
          Apply filters
        </Button>
        {hasRequirementFilters(filters) ? (
          <Button asChild variant="ghost" size="sm">
            <Link href="/requirements">Clear all</Link>
          </Button>
        ) : null}
      </div>
    </form>
  );
}
