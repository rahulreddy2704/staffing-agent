"use client";

import { CircleAlert, Inbox } from "lucide-react";
import type { MouseEvent } from "react";

import { EmptyState } from "@/components/empty-state";
import { ChannelIcon, ReplyLabelBadge } from "@/components/outreach/badges";
import { RelativeTime } from "@/components/relative-time";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { CHANNEL_LABELS, INBOX_PAGE_SIZE, INBOX_VIEWS, inboxHref, jobRefTitle, shownBody, threadTitle, type Channel, type InboxParams, type InboxView, type Thread, type ThreadList } from "@/lib/outreach";
import { cn } from "@/lib/utils";

const EMPTY_TEXT: Record<InboxView, string> = {
  all: "Texts and emails you send to candidates, and their replies, show up here.",
  needs_reply: "Nothing is waiting on a reply.",
  interested: "No one has said they're interested yet.",
  unread: "You're all caught up.",
  unknown: "No messages from numbers or addresses that aren't on a candidate.",
};

/** A plain click opens in place (`onOpen`); a modified click opens a new tab as usual. */
function inPlace(event: MouseEvent<HTMLAnchorElement>, open: () => void) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  open();
}

function Row({ thread, params, selected, onOpen }: { thread: Thread; params: InboxParams; selected: boolean; onOpen: () => void }) {
  const unread = thread.unread_count > 0;
  const name = threadTitle(thread);
  return (
    <li>
      <a
        href={inboxHref({ ...params, thread: thread.id })}
        onClick={(event) => inPlace(event, onOpen)}
        aria-current={selected ? "true" : undefined}
        className={cn(
          "flex gap-3 px-3 py-3 text-sm outline-none hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset",
          selected && "bg-muted",
        )}
      >
        <ChannelIcon channel={thread.channel} className="mt-0.5" />
        <span className="min-w-0 flex-1 space-y-1">
          <span className="flex items-center justify-between gap-2">
            <span className={cn("truncate [overflow-wrap:anywhere]", unread ? "font-semibold" : "font-medium")}>
              {name}
              <span className="sr-only">, {CHANNEL_LABELS[thread.channel].toLowerCase()}</span>
            </span>
            {thread.last_message_at ? <RelativeTime value={thread.last_message_at} className="shrink-0 text-xs text-muted-foreground" /> : null}
          </span>
          {thread.job ? <span className="block truncate text-xs text-muted-foreground">{jobRefTitle(thread.job)}</span> : null}
          <span className="flex items-center gap-2">
            {thread.last_label ? <ReplyLabelBadge label={thread.last_label} /> : null}
            <span className={cn("min-w-0 flex-1 truncate", unread ? "text-foreground" : "text-muted-foreground")}>
              {thread.last_direction === "outbound" ? `Sent: ${shownBody(thread.preview ?? "")}` : thread.preview}
            </span>
            {unread ? (
              <Badge className="tabular-nums">
                {thread.unread_count}
                <span className="sr-only"> unread</span>
              </Badge>
            ) : null}
          </span>
        </span>
      </a>
    </li>
  );
}

/** The Inbox's left side: views with counts, a channel filter, the conversations and pages. */
export function ThreadListPanel({
  data,
  error,
  params,
  onChange,
  onOpen,
  onRetry,
}: {
  data: ThreadList | null;
  error: string | null;
  params: InboxParams;
  onChange: (next: Partial<InboxParams>) => void;
  onOpen: (threadId: string) => void;
  onRetry: () => void;
}) {
  const pages = data ? Math.max(1, Math.ceil(data.total / INBOX_PAGE_SIZE)) : 1;
  const first = data && data.total ? (params.page - 1) * INBOX_PAGE_SIZE + 1 : 0;
  const last = data ? Math.min(params.page * INBOX_PAGE_SIZE, data.total) : 0;

  return (
    <div className="space-y-3">
      <div role="group" aria-label="Show conversations" className="flex flex-wrap gap-1">
        {INBOX_VIEWS.map((item) => {
          const count = data && item.id !== "unknown" ? data.counts[item.id] : null;
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={params.view === item.id}
              onClick={() => onChange({ view: item.id, page: 1 })}
              className={cn(
                "rounded-md px-3 py-1.5 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                params.view === item.id ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {item.label}
              {count !== null ? <span className="ml-1.5 text-xs text-muted-foreground tabular-nums">{count}</span> : null}
            </button>
          );
        })}
      </div>
      <div className="flex items-center gap-2">
        <Label htmlFor="inbox-channel" className="text-sm text-muted-foreground">
          Channel
        </Label>
        <NativeSelect id="inbox-channel" size="sm" value={params.channel ?? ""} onChange={(event) => onChange({ channel: (event.target.value || null) as Channel | null, page: 1 })}>
          <NativeSelectOption value="">Texts and emails</NativeSelectOption>
          <NativeSelectOption value="sms">Texts</NativeSelectOption>
          <NativeSelectOption value="email">Emails</NativeSelectOption>
        </NativeSelect>
      </div>

      {error ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
            <p>{error}</p>
            <Button size="sm" variant="outline" onClick={onRetry}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : data === null ? (
        <div className="space-y-2" aria-busy="true">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
          <p role="status" className="sr-only">
            Loading conversations…
          </p>
        </div>
      ) : data.items.length === 0 && params.page > 1 ? (
        <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">
          This page is empty now.{" "}
          <button type="button" className="font-medium text-foreground underline underline-offset-4" onClick={() => onChange({ page: 1 })}>
            Go to the first page
          </button>
        </p>
      ) : data.items.length === 0 ? (
        <EmptyState icon={Inbox} title={params.view === "all" && !params.channel ? "No conversations yet" : "Nothing here"} description={EMPTY_TEXT[params.view]} />
      ) : (
        <>
          <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="Conversations">
            {data.items.map((thread) => (
              <Row key={thread.id} thread={thread} params={params} selected={thread.id === params.thread} onOpen={() => onOpen(thread.id)} />
            ))}
          </ul>
          {pages > 1 ? (
            <nav aria-label="Pagination" className="flex items-center justify-between gap-4 text-sm">
              <p className="text-muted-foreground" aria-live="polite">
                {first}–{last} of {data.total}
              </p>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" disabled={params.page <= 1} onClick={() => onChange({ page: params.page - 1 })}>
                  Previous
                </Button>
                <Button variant="outline" size="sm" disabled={params.page >= pages} onClick={() => onChange({ page: params.page + 1 })}>
                  Next
                </Button>
              </div>
            </nav>
          ) : null}
        </>
      )}
    </div>
  );
}
