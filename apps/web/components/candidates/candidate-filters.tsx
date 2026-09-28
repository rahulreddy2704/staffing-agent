import { Search } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { STATUS_LABELS, WORK_AUTHORIZATION_LABELS, hasFilters, type CandidateFilters } from "@/lib/candidates";

/**
 * Search and filters as a plain GET form: the URL holds the state, so results are shareable,
 * survive a refresh, and work before JavaScript loads.
 */
export function CandidateFiltersForm({ filters }: { filters: CandidateFilters }) {
  return (
    <form method="get" action="/candidates" role="search" aria-label="Search candidates" className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative min-w-0 flex-1">
          <Label htmlFor="candidate-q" className="sr-only">
            Keywords
          </Label>
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            id="candidate-q"
            name="q"
            type="search"
            defaultValue={filters.q}
            placeholder="Name, title, skill, email, phone or any word in the resume"
            maxLength={200}
            className="pl-8"
          />
        </div>
        <Button type="submit">Search</Button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="space-y-1.5">
          <Label htmlFor="candidate-skills">Skills</Label>
          <Input id="candidate-skills" name="skills" defaultValue={filters.skills} placeholder="Python, SQL" maxLength={300} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="candidate-location">Location</Label>
          <Input
            id="candidate-location"
            name="location"
            defaultValue={filters.location}
            placeholder="Austin, TX"
            maxLength={200}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="candidate-auth">Work authorization</Label>
          <NativeSelect id="candidate-auth" name="work_authorization" defaultValue={filters.workAuthorization} className="w-full">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(WORK_AUTHORIZATION_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="candidate-status">Status</Label>
          <NativeSelect id="candidate-status" name="status" defaultValue={filters.status} className="w-full">
            <NativeSelectOption value="">Any</NativeSelectOption>
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <NativeSelectOption key={value} value={value}>
                {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="candidate-contacted">Last contacted</Label>
          <NativeSelect id="candidate-contacted" name="contacted" defaultValue={filters.contacted} className="w-full">
            <NativeSelectOption value="">Any time</NativeSelectOption>
            <NativeSelectOption value="30d">In the last 30 days</NativeSelectOption>
            <NativeSelectOption value="90d">Not in the last 90 days</NativeSelectOption>
            <NativeSelectOption value="never">Never contacted</NativeSelectOption>
          </NativeSelect>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <Button type="submit" variant="outline" size="sm">
          Apply filters
        </Button>
        {hasFilters(filters) ? (
          <Button asChild variant="ghost" size="sm">
            <Link href="/candidates">Clear all</Link>
          </Button>
        ) : null}
      </div>
    </form>
  );
}
