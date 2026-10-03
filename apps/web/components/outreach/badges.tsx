import { Mail, MessageSquare } from "lucide-react";
import type { ComponentProps } from "react";

import { Badge } from "@/components/ui/badge";
import { BLOCK_REASON_LABELS, CHANNEL_LABELS, MESSAGE_STATUS_LABELS, REPLY_LABELS, type BlockReason, type Channel, type MessageStatus, type ReplyLabel } from "@/lib/outreach";
import { cn } from "@/lib/utils";

type BadgeVariant = ComponentProps<typeof Badge>["variant"];

const POSITIVE = "border-emerald-600/40 text-emerald-800 dark:text-emerald-300";
const CAUTION = "border-amber-600/40 text-amber-800 dark:text-amber-300";

const LABEL_STYLES: Record<ReplyLabel, { variant: BadgeVariant; className?: string }> = {
  interested: { variant: "outline", className: cn(POSITIVE, "bg-emerald-600/10") },
  not_interested: { variant: "secondary" },
  question: { variant: "outline", className: CAUTION },
  wrong_number: { variant: "outline" },
  opt_out: { variant: "destructive" },
  opt_in: { variant: "outline", className: POSITIVE },
  other: { variant: "outline", className: "text-muted-foreground" },
};

/** A reply's label: Interested, Not interested, Question, Wrong number, Opted out… */
export function ReplyLabelBadge({ label, className, title }: { label: ReplyLabel; className?: string; title?: string }) {
  const style = LABEL_STYLES[label] ?? LABEL_STYLES.other;
  return (
    <Badge variant={style.variant} className={cn("font-normal", style.className, className)} title={title}>
      {REPLY_LABELS[label] ?? label}
    </Badge>
  );
}

export function ChannelIcon({ channel, className }: { channel: Channel; className?: string }) {
  const Icon = channel === "sms" ? MessageSquare : Mail;
  return <Icon className={cn("size-4 shrink-0 text-muted-foreground", className)} aria-hidden="true" />;
}

/** "Text" or "Email" with its icon. */
export function ChannelName({ channel }: { channel: Channel }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <ChannelIcon channel={channel} />
      {CHANNEL_LABELS[channel]}
    </span>
  );
}

const STATUS_VARIANTS: Record<MessageStatus, BadgeVariant> = {
  scheduled: "outline",
  queued: "secondary",
  sending: "secondary",
  sent: "outline",
  delivered: "outline",
  failed: "destructive",
  blocked: "destructive",
  received: "outline",
};

/** "Sent", "Blocked: opted out"… */
export function MessageStatusBadge({ status, blockReason }: { status: MessageStatus; blockReason?: BlockReason | null }) {
  const reason = status === "blocked" && blockReason ? `: ${BLOCK_REASON_LABELS[blockReason] ?? blockReason}` : "";
  return (
    <Badge variant={STATUS_VARIANTS[status] ?? "outline"} className={cn("font-normal", status === "delivered" && POSITIVE)}>
      {MESSAGE_STATUS_LABELS[status] ?? status}
      {reason}
    </Badge>
  );
}
