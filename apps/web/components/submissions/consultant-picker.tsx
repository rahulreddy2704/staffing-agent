"use client";

import { Search } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import { BENCH_STATUS_LABELS, daysOnBenchLabel, type BenchConsultant, type BenchList } from "@/lib/bench";
import { WORK_AUTHORIZATION_LABELS } from "@/lib/candidates";
import type { ApplyCandidate } from "@/components/submissions/apply-sheet";

const SEARCH_DELAY_MS = 250;

/** Pick a consultant on the bench (not paused or placed) to apply to this requirement. */
export function ConsultantPicker({ open, onClose, onPick }: { open: boolean; onClose: () => void; onPick: (candidate: ApplyCandidate) => void }) {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<BenchConsultant[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let current = true;
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ limit: "20", sort: "days" });
      // Everyone being marketed, including those already submitted elsewhere; not paused or placed.
      for (const status of ["on_bench", "marketing", "submitted", "interviewing"]) params.append("status", status);
      if (query.trim()) params.set("q", query.trim());
      api<BenchList>(`/bench?${params}`)
        .then((list) => {
          if (!current) return;
          setItems(list.items);
          setError(null);
        })
        .catch((err) => {
          if (current) setError(err instanceof ApiError ? err.message : "Couldn't load the bench.");
        });
    }, SEARCH_DELAY_MS);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  return (
    <Sheet open={open} onOpenChange={(next) => (next ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>Apply a consultant</SheetTitle>
          <SheetDescription>Consultants on the bench, except paused and placed ones.</SheetDescription>
        </SheetHeader>
        <div className="space-y-3 px-4 pb-4">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input aria-label="Search the bench" placeholder="Name, title or skill" value={query} onChange={(event) => setQuery(event.target.value)} className="pl-8" />
          </div>
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
          {items === null ? (
            <p className="text-sm text-muted-foreground">Loading…</p>
          ) : items.length === 0 ? (
            <p className="text-sm text-muted-foreground">No one on the bench matches.</p>
          ) : (
            <ul className="divide-y" aria-label="Bench consultants">
              {items.map((consultant) => (
                <li key={consultant.id} className="flex items-center justify-between gap-3 py-2.5">
                  <div className="min-w-0 text-sm">
                    <p className="truncate font-medium">{consultant.full_name}</p>
                    <p className="truncate text-muted-foreground">
                      {[
                        consultant.title,
                        consultant.work_authorization ? WORK_AUTHORIZATION_LABELS[consultant.work_authorization] : null,
                        BENCH_STATUS_LABELS[consultant.bench_status],
                        daysOnBenchLabel(consultant.days_on_bench),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => onPick({ id: consultant.id, full_name: consultant.full_name })} aria-label={`Apply ${consultant.full_name}`}>
                    Apply
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
