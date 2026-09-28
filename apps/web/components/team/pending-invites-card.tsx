"use client";

import { LoaderCircle } from "lucide-react";
import { useState } from "react";

import { FormAlert } from "@/components/form";
import { RelativeTime } from "@/components/relative-time";
import { InviteStatusBadge, RoleBadge } from "@/components/team/badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Invite, InviteStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Treats a pending invite past its expiry as expired, in case the API expires lazily. */
function effectiveStatus(invite: Invite, now: number): InviteStatus {
  if (invite.status === "pending" && Date.parse(invite.expires_at) <= now) return "expired";
  return invite.status;
}

interface PendingInvitesCardProps {
  invites: Invite[];
  revokingId: string | null;
  notice: string | null;
  error: string | null;
  onRevoke: (invite: Invite) => void;
}

export function PendingInvitesCard({ invites, revokingId, notice, error, onRevoke }: PendingInvitesCardProps) {
  // The time the card mounted: expiry is shown as of then, not re-checked on every render.
  const [now] = useState(() => Date.now());
  // Accepted invites show up as members; revoked ones are no longer actionable.
  const rows = invites
    .map((invite) => ({ invite, status: effectiveStatus(invite, now) }))
    .filter(({ status }) => status === "pending" || status === "expired");

  return (
    <section aria-labelledby="pending-invites-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="pending-invites-title">Pending invites</h2>
          </CardTitle>
          <CardDescription>Invites that haven&apos;t been accepted yet.</CardDescription>
        </CardHeader>
        <CardContent>
          <p role="status" className={cn(notice ? "text-sm text-muted-foreground" : "sr-only")}>
            {notice ?? ""}
          </p>
          <FormAlert message={error} />
          {rows.length === 0 ? (
            <p className="text-sm text-muted-foreground">No pending invites.</p>
          ) : (
            <Table aria-labelledby="pending-invites-title">
              <TableHeader>
                <TableRow>
                  <TableHead>Email</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Expires</TableHead>
                  <TableHead className="text-right">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map(({ invite, status }) => {
                  const revoking = revokingId === invite.id;
                  return (
                    <TableRow key={invite.id}>
                      <TableCell className="font-medium">{invite.email}</TableCell>
                      <TableCell>
                        <RoleBadge role={invite.role} />
                      </TableCell>
                      <TableCell>
                        <InviteStatusBadge status={status} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        <RelativeTime value={invite.expires_at} now={now} />
                      </TableCell>
                      <TableCell className="text-right">
                        {status === "pending" ? (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={revokingId !== null}
                            onClick={() => onRevoke(invite)}
                            aria-label={`Revoke invite for ${invite.email}`}
                          >
                            {revoking ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
                            {revoking ? "Revoking…" : "Revoke"}
                          </Button>
                        ) : null}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
