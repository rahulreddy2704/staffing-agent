"use client";

import { ArrowLeft, CircleAlert, Ban } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { ChannelName } from "@/components/outreach/badges";
import { MessageBubble } from "@/components/outreach/message-bubble";
import { ReplyComposer } from "@/components/outreach/reply-composer";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { formatAddress, jobRefTitle, threadTitle, type OutreachMessage, type ReplyLabel, type ThreadDetail } from "@/lib/outreach";

function OptedOut({ detail }: { detail: ThreadDetail }) {
  const { thread } = detail;
  const who = thread.candidate?.full_name ?? "This contact";
  return (
    <Alert variant="destructive">
      <Ban aria-hidden="true" />
      <AlertDescription>
        <p>
          {thread.channel === "sms"
            ? `${who} opted out of texts. Nothing more goes to this number unless they reply START.`
            : `${who} unsubscribed from email. Nothing more goes to this address.`}{" "}
          If a reply was misread as an opt-out, correct its label.
        </p>
      </AlertDescription>
    </Alert>
  );
}

/**
 * The open conversation: who it's with, the jobs it's about, the messages and the reply box.
 * `onChanged` reloads the conversation and the list after a reply or a label change.
 */
export function Conversation({
  detail,
  error,
  onBack,
  onRetry,
  onChanged,
}: {
  detail: ThreadDetail | null;
  error: string | null;
  onBack: () => void;
  onRetry: () => void;
  onChanged: () => Promise<void>;
}) {
  const [labelling, setLabelling] = useState<string | null>(null);
  const [labelError, setLabelError] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const count = detail?.messages.length ?? 0;
  const threadId = detail?.thread.id;

  // Keep the newest message in view when the conversation opens and when one arrives.
  useEffect(() => {
    const element = scroller.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [threadId, count]);

  async function relabel(message: OutreachMessage, label: ReplyLabel) {
    if (label === message.label) return;
    setLabelling(message.id);
    setLabelError(null);
    try {
      await api<OutreachMessage>(`/outreach/messages/${encodeURIComponent(message.id)}`, { method: "PATCH", body: { label } });
      await onChanged();
    } catch (err) {
      setLabelError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setLabelling(null);
    }
  }

  const back = (
    <Button variant="ghost" size="sm" className="lg:hidden" onClick={onBack}>
      <ArrowLeft aria-hidden="true" />
      All conversations
    </Button>
  );

  if (error) {
    return (
      <div className="space-y-3">
        {back}
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
            <p>{error}</p>
            <Button size="sm" variant="outline" onClick={onRetry}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }
  if (detail === null) {
    return (
      <div className="space-y-3" aria-busy="true">
        {back}
        <Skeleton className="h-8 w-1/2" />
        <Skeleton className="h-20 w-3/4" />
        <Skeleton className="ml-auto h-20 w-3/4" />
        <p role="status" className="sr-only">
          Loading the conversation…
        </p>
      </div>
    );
  }

  const { thread, messages, jobs } = detail;
  const name = threadTitle(thread);
  return (
    <div className="flex flex-col gap-4 rounded-xl border bg-card p-4">
      {back}
      <header className="space-y-1">
        <h2 id="conversation-title" className="text-lg font-semibold [overflow-wrap:anywhere]">
          {name}
        </h2>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
          <ChannelName channel={thread.channel} />
          {thread.candidate ? <span className="[overflow-wrap:anywhere]">{formatAddress(thread.channel, thread.address)}</span> : <span>Not on any candidate yet</span>}
          {thread.candidate ? (
            <Link href={`/candidates/${thread.candidate.id}`} prefetch={false} className="font-medium text-foreground underline-offset-4 hover:underline">
              View profile
            </Link>
          ) : null}
        </p>
        {jobs.length ? (
          <p className="text-sm text-muted-foreground">
            About{" "}
            {jobs.map((job, index) => (
              <span key={job.id}>
                {index ? ", " : null}
                <Link href={`/jobs/${job.id}`} prefetch={false} className="font-medium text-foreground underline-offset-4 hover:underline">
                  {jobRefTitle(job)}
                </Link>
              </span>
            ))}
          </p>
        ) : null}
      </header>

      {detail.opted_out ? <OptedOut detail={detail} /> : null}
      {labelError ? (
        <p role="alert" className="text-sm text-destructive">
          {labelError}
        </p>
      ) : null}

      <div ref={scroller} className="max-h-[55vh] min-h-40 overflow-y-auto pr-1">
        {messages.length ? (
          <ol className="space-y-3" aria-label="Messages">
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} senderName={name} labelBusy={labelling === message.id} onLabel={(label) => relabel(message, label)} />
            ))}
          </ol>
        ) : (
          <p className="py-8 text-center text-sm text-muted-foreground">No messages in this conversation yet.</p>
        )}
      </div>

      <ReplyComposer key={thread.id} threadId={thread.id} channel={thread.channel} blocked={detail.reply_block} onSent={() => void onChanged()} />
    </div>
  );
}
