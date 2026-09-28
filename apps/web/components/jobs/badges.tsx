import type { ComponentProps } from "react";

import { Badge } from "@/components/ui/badge";
import { JOB_STATUS_LABELS, PRIORITY_LABELS } from "@/lib/jobs";
import type { JobParseStatus, JobPriority, JobStatus } from "@/lib/types";

type BadgeVariant = ComponentProps<typeof Badge>["variant"];

const STATUS_VARIANTS: Record<JobStatus, BadgeVariant> = {
  draft: "secondary",
  active: "default",
  on_hold: "outline",
  filled: "outline",
  closed: "outline",
};

export function JobStatusBadge({ status }: { status: JobStatus }) {
  return <Badge variant={STATUS_VARIANTS[status] ?? "outline"}>{JOB_STATUS_LABELS[status] ?? status}</Badge>;
}

export function PriorityBadge({ priority }: { priority: JobPriority }) {
  if (priority === "normal") return null;
  const variant: BadgeVariant = priority === "urgent" ? "destructive" : priority === "high" ? "secondary" : "outline";
  return <Badge variant={variant}>{PRIORITY_LABELS[priority]}</Badge>;
}

export function ParseBadge({ status }: { status: JobParseStatus | null }) {
  if (status === "queued") return <Badge variant="secondary">Reading…</Badge>;
  if (status === "failed") return <Badge variant="destructive">Couldn&apos;t read</Badge>;
  return null;
}
