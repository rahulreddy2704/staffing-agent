import type { ComponentProps } from "react";

import { Badge } from "@/components/ui/badge";
import { IMPORT_STATUS_LABELS, RESUME_STATUS_LABELS, STATUS_LABELS } from "@/lib/candidates";
import type { CandidateStatus, ImportStatus, ResumeStatus } from "@/lib/types";

type BadgeVariant = ComponentProps<typeof Badge>["variant"];

const STATUS_VARIANTS: Record<CandidateStatus, BadgeVariant> = {
  active: "secondary",
  placed: "default",
  inactive: "outline",
  do_not_use: "destructive",
};

export function CandidateStatusBadge({ status }: { status: CandidateStatus }) {
  return <Badge variant={STATUS_VARIANTS[status] ?? "outline"}>{STATUS_LABELS[status] ?? status}</Badge>;
}

const RESUME_VARIANTS: Record<ResumeStatus, BadgeVariant> = {
  queued: "secondary",
  parsed: "outline",
  failed: "destructive",
  duplicate: "outline",
};

export function ResumeStatusBadge({ status }: { status: ResumeStatus }) {
  return <Badge variant={RESUME_VARIANTS[status] ?? "outline"}>{RESUME_STATUS_LABELS[status] ?? status}</Badge>;
}

const IMPORT_VARIANTS: Record<ImportStatus, BadgeVariant> = {
  pending_mapping: "secondary",
  queued: "secondary",
  processing: "secondary",
  completed: "outline",
  failed: "destructive",
};

export function ImportStatusBadge({ status }: { status: ImportStatus }) {
  return <Badge variant={IMPORT_VARIANTS[status] ?? "outline"}>{IMPORT_STATUS_LABELS[status] ?? status}</Badge>;
}

/** Skill chips, with a "+N" chip for the rest when `max` is set. */
export function SkillChips({ skills, max }: { skills: string[]; max?: number }) {
  const shown = max === undefined ? skills : skills.slice(0, max);
  const hidden = skills.length - shown.length;
  if (skills.length === 0) return <span className="text-muted-foreground">None listed</span>;
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Skills">
      {shown.map((skill) => (
        <li key={skill}>
          <Badge variant="outline" className="font-normal">
            {skill}
          </Badge>
        </li>
      ))}
      {hidden > 0 ? (
        <li>
          <Badge variant="secondary" title={skills.slice(shown.length).join(", ")}>
            +{hidden}
          </Badge>
        </li>
      ) : null}
    </ul>
  );
}
