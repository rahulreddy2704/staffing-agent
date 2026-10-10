"use client";

import { ChevronDown, Clock, LoaderCircle, Sparkles } from "lucide-react";

import { MessageStatusBadge, ReplyLabelBadge } from "@/components/outreach/badges";
import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { formatDateTime } from "@/lib/format";
import { LABEL_SOURCE_LABELS, REPLY_LABELS, confidenceText, shownBody, type OutreachMessage, type ReplyLabel } from "@/lib/outreach";
import { cn } from "@/lib/utils";

const LABELS = Object.keys(REPLY_LABELS) as ReplyLabel[];

/** "AI, 92%" / "keyword" / "recruiter": who sorted the reply, and how sure the AI was. */
function labelSource(message: OutreachMessage): string | null {
  if (!message.label_source) return null;
  const source = LABEL_SOURCE_LABELS[message.label_source] ?? message.label_source;
  const confidence = message.label_source === "ai" ? confidenceText(message.label_confidence) : null;
  return confidence ? `${source}, ${confidence}` : source;
}

function LabelMenu({ message, busy, onLabel }: { message: OutreachMessage; busy: boolean; onLabel: (label: ReplyLabel) => void }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="xs" disabled={busy} aria-label={message.label ? "Correct the label" : "Label this reply"}>
          {busy ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {message.label ? "Correct" : "Label"}
          <ChevronDown aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-48">
        <DropdownMenuLabel>What did they mean?</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={message.label ?? ""} onValueChange={(value) => onLabel(value as ReplyLabel)}>
          {LABELS.map((label) => (
            <DropdownMenuRadioItem key={label} value={label}>
              {REPLY_LABELS[label]}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** One message in a conversation: ours on the right with its status, theirs on the left with its label. */
export function MessageBubble({
  message,
  senderName,
  labelBusy,
  onLabel,
}: {
  message: OutreachMessage;
  /** Who wrote an inbound message. */
  senderName: string;
  labelBusy: boolean;
  onLabel: (label: ReplyLabel) => void;
}) {
  const inbound = message.direction === "inbound";
  const source = labelSource(message);
  return (
    <li className={cn("flex", inbound ? "justify-start" : "justify-end")}>
      <article
        className={cn("max-w-[85%] space-y-1.5 rounded-xl border px-3 py-2 text-sm", inbound ? "rounded-bl-sm bg-card" : "rounded-br-sm border-primary/20 bg-primary/5")}
        aria-label={`${inbound ? senderName : "Sent"}, ${formatDateTime(message.created_at)}`}
      >
        <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{inbound ? senderName : "Sent"}</span>
          <RelativeTime value={message.created_at} />
          {!inbound && message.nudge ? (
            <Badge variant="outline" className="font-normal" title="Sent automatically by a follow-up rule">
              Automatic nudge
            </Badge>
          ) : null}
          {!inbound && message.personalized ? (
            <span className="inline-flex items-center gap-0.5" title="Includes an AI note">
              <Sparkles className="size-3" aria-hidden="true" />
              AI note
            </span>
          ) : null}
        </p>
        {message.subject ? <p className="font-medium [overflow-wrap:anywhere]">{message.subject}</p> : null}
        <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{inbound ? message.body : shownBody(message.body)}</p>

        {inbound ? (
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            {message.label ? (
              <>
                <ReplyLabelBadge label={message.label} title={message.label_reason ?? undefined} />
                {source ? <span className="text-xs text-muted-foreground">by {source}</span> : null}
              </>
            ) : (
              <Badge variant="outline" className="font-normal text-muted-foreground">
                Not sorted yet
              </Badge>
            )}
            <LabelMenu message={message} busy={labelBusy} onLabel={onLabel} />
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2 pt-0.5 text-xs text-muted-foreground">
            <MessageStatusBadge status={message.status} blockReason={message.block_reason} />
            {message.status === "scheduled" && message.send_after ? (
              <span className="inline-flex items-center gap-1">
                <Clock className="size-3" aria-hidden="true" />
                Held until {formatDateTime(message.send_after)}
              </span>
            ) : null}
            {message.status === "failed" && message.error ? <span className="text-destructive">{message.error}</span> : null}
          </div>
        )}
      </article>
    </li>
  );
}
