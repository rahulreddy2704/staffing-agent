"use client";

import { LoaderCircle, Search, UserPlus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import type { BenchActionResult } from "@/lib/bench";
import { formatLocation, workAuthorizationLabel } from "@/lib/candidates";
import type { CandidateList, CandidateListItem } from "@/lib/types";

const RESULTS = 25;

/** Search the candidates who aren't on the bench yet and add the chosen ones (status: on bench). */
export function AddConsultants() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<CandidateListItem[] | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search(event?: FormEvent) {
    event?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const query = new URLSearchParams({ bench: "false", limit: String(RESULTS), sort: q.trim() ? "relevance" : "updated" });
      if (q.trim()) query.set("q", q.trim());
      setResults((await api<CandidateList>(`/candidates?${query}`)).items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function add() {
    setBusy(true);
    setError(null);
    try {
      await api<BenchActionResult>("/bench/actions", { method: "POST", body: { candidate_ids: [...selected], action: "add" } });
      setOpen(false);
      setSelected(new Set());
      setResults(null);
      setQ("");
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  function toggle(id: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <>
      <Button
        onClick={() => {
          setOpen(true);
          if (results === null) void search();
        }}
      >
        <UserPlus aria-hidden="true" />
        Add consultants
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent className="sm:max-w-md">
          <SheetHeader>
            <SheetTitle>Add consultants to the bench</SheetTitle>
            <SheetDescription>Pick candidates to market to C2C requirements. They start as On bench from today.</SheetDescription>
          </SheetHeader>
          <div className="flex min-h-0 flex-1 flex-col gap-3 px-4">
            <form onSubmit={search} role="search" aria-label="Find candidates to add" className="flex gap-2">
              <div className="relative min-w-0 flex-1">
                <Label htmlFor="add-q" className="sr-only">
                  Search candidates
                </Label>
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                <Input id="add-q" type="search" value={q} onChange={(event) => setQ(event.target.value)} placeholder="Name, title or skill" className="pl-8" />
              </div>
              <Button type="submit" variant="outline" disabled={busy}>
                Search
              </Button>
            </form>
            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}
            <div className="min-h-0 flex-1 overflow-y-auto">
              {results === null || (busy && results.length === 0) ? (
                <p className="flex items-center gap-2 text-sm text-muted-foreground">
                  <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
                  Loading…
                </p>
              ) : results.length === 0 ? (
                <p className="text-sm text-muted-foreground">No candidates found who aren&apos;t on the bench already.</p>
              ) : (
                <ul className="divide-y" aria-label="Candidates">
                  {results.map((candidate) => {
                    const details = [candidate.title, workAuthorizationLabel(candidate.work_authorization), formatLocation(candidate)].filter(Boolean).join(" · ");
                    return (
                      <li key={candidate.id}>
                        <label className="flex cursor-pointer items-start gap-3 py-2.5">
                          <input type="checkbox" checked={selected.has(candidate.id)} onChange={() => toggle(candidate.id)} className="mt-0.5 size-4 accent-primary" />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium">{candidate.full_name}</span>
                            {details ? <span className="block truncate text-xs text-muted-foreground">{details}</span> : null}
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
          <SheetFooter>
            <Button onClick={add} disabled={busy || selected.size === 0}>
              {selected.size === 1 ? "Add 1 to the bench" : `Add ${selected.size} to the bench`}
            </Button>
          </SheetFooter>
        </SheetContent>
      </Sheet>
    </>
  );
}
