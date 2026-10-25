"use client";

import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";
import type { RawPosting, RawPostingDetail, Source } from "@/lib/sources";

interface RecentPostingsProps {
  postings: RawPosting[];
  total: number;
  sources: Source[];
}

function from(posting: RawPosting): string {
  return posting.company ?? posting.sender_name ?? posting.sender_email ?? "Unknown";
}

/** "New" means it arrived in the last hour, the same window as the strip's count. */
function isNew(posting: RawPosting): boolean {
  return Date.now() - new Date(posting.fetched_at).getTime() < 60 * 60 * 1000;
}

/** What the sources brought in, as delivered. BS2 turns these into C2C requirements. */
export function RecentPostings({ postings, total, sources }: RecentPostingsProps) {
  const [open, setOpen] = useState<RawPostingDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const names = new Map(sources.map((source) => [source.id, source.name]));

  async function show(posting: RawPosting) {
    setError(null);
    try {
      setOpen(await api<RawPostingDetail>(`/raw-postings/${encodeURIComponent(posting.id)}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't open the posting.");
    }
  }

  return (
    <section aria-labelledby="postings-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="postings-title">Recent postings</h2>
          </CardTitle>
          <CardDescription>
            {total === 0
              ? "Nothing has come in yet. Postings appear here after a source runs."
              : `The newest ${postings.length} of ${total} raw postings, as the sources delivered them.`}
          </CardDescription>
        </CardHeader>
        {postings.length ? (
          <CardContent>
            {error ? (
              <p role="alert" className="mb-2 text-sm text-destructive">
                {error}
              </p>
            ) : null}
            <Table aria-labelledby="postings-title">
              <TableHeader>
                <TableRow>
                  <TableHead>Title</TableHead>
                  <TableHead>From</TableHead>
                  <TableHead>Source</TableHead>
                  <TableHead>Fetched</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {postings.map((posting) => (
                  <TableRow key={posting.id}>
                    <TableCell className="max-w-80 font-medium">
                      <button type="button" onClick={() => show(posting)} className="text-left underline-offset-4 hover:underline [overflow-wrap:anywhere]">
                        {posting.title ?? "Untitled posting"}
                      </button>
                      {isNew(posting) ? (
                        <Badge variant="secondary" className="ml-2">
                          New
                        </Badge>
                      ) : null}
                      {posting.location_text ? <span className="block text-xs text-muted-foreground">{posting.location_text}</span> : null}
                    </TableCell>
                    <TableCell className="text-muted-foreground [overflow-wrap:anywhere]">{from(posting)}</TableCell>
                    <TableCell className="text-muted-foreground">{names.get(posting.source_id) ?? "Removed source"}</TableCell>
                    <TableCell className="text-muted-foreground">
                      <RelativeTime value={posting.fetched_at} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        ) : null}
      </Card>

      <Sheet open={open !== null} onOpenChange={(isOpen) => (isOpen ? null : setOpen(null))}>
        <SheetContent className="overflow-y-auto sm:max-w-xl">
          <SheetHeader>
            <SheetTitle>{open?.title ?? "Untitled posting"}</SheetTitle>
            <SheetDescription>
              {open ? `${from(open)}${open.location_text ? ` · ${open.location_text}` : ""}` : null}
            </SheetDescription>
          </SheetHeader>
          {open ? (
            <div className="space-y-3 px-4 pb-4 text-sm">
              {open.url && /^https?:\/\//i.test(open.url) ? (
                <a href={open.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium underline-offset-4 hover:underline">
                  View original posting
                  <ExternalLink className="size-3.5" aria-hidden="true" />
                  <span className="sr-only">(opens in a new tab)</span>
                </a>
              ) : null}
              <pre className="font-sans text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{open.body}</pre>
            </div>
          ) : null}
        </SheetContent>
      </Sheet>
    </section>
  );
}
