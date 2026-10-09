import type { ComponentProps } from "react";

import { Badge } from "@/components/ui/badge";
import { roleLabel } from "@/lib/format";
import type { InviteStatus, Role } from "@/lib/types";

type BadgeVariant = ComponentProps<typeof Badge>["variant"];

const ROLE_VARIANTS: Record<Role, BadgeVariant> = {
  owner: "default",
  admin: "secondary",
  recruiter: "outline",
  bench_sales: "outline",
};

export function RoleBadge({ role }: { role: Role }) {
  return <Badge variant={ROLE_VARIANTS[role] ?? "outline"}>{roleLabel(role)}</Badge>;
}

const STATUS_BADGES: Record<InviteStatus, { label: string; variant: BadgeVariant }> = {
  pending: { label: "Pending", variant: "secondary" },
  expired: { label: "Expired", variant: "outline" },
  accepted: { label: "Accepted", variant: "default" },
  revoked: { label: "Revoked", variant: "destructive" },
};

export function InviteStatusBadge({ status }: { status: InviteStatus }) {
  const badge = STATUS_BADGES[status] ?? { label: status, variant: "outline" };
  return <Badge variant={badge.variant}>{badge.label}</Badge>;
}
