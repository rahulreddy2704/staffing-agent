"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormAlert } from "@/components/form";
import { RelativeTime } from "@/components/relative-time";
import { RoleBadge } from "@/components/team/badges";
import { CopyField } from "@/components/team/copy-field";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { PasswordResetLink, Role, User } from "@/lib/types";

interface MembersCardProps {
  members: User[];
  currentUserId: string;
  viewerRole: Role;
}

/** Owners and admins manage others (never themselves); only owners manage owners. */
function canManage(viewerRole: Role, member: User, currentUserId: string): boolean {
  if (member.id === currentUserId || viewerRole === "recruiter") return false;
  return member.role !== "owner" || viewerRole === "owner";
}

export function MembersCard({ members, currentUserId, viewerRole }: MembersCardProps) {
  const router = useRouter();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reset, setReset] = useState<{ name: string; link: PasswordResetLink } | null>(null);
  const showActions = viewerRole !== "recruiter";
  const summary =
    members.length === 1 ? "1 person has access to this workspace." : `${members.length} people have access to this workspace.`;

  async function act(member: User, action: "deactivate" | "reactivate" | "password-reset") {
    setBusyId(member.id);
    setError(null);
    try {
      const result = await api<User | PasswordResetLink>(`/users/${member.id}/${action}`, { method: "POST" });
      if (action === "password-reset") setReset({ name: member.name, link: result as PasswordResetLink });
      else router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section aria-labelledby="team-members-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="team-members-title">Team members</h2>
          </CardTitle>
          <CardDescription>{summary}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <FormAlert message={error} />
          {reset ? (
            <div className="space-y-2 rounded-md border bg-muted/40 p-3">
              <CopyField id="password-reset-link" label={`Password reset link for ${reset.name}`} value={reset.link.reset_url} />
              <p className="text-sm text-muted-foreground">
                Send it to them yourself; it isn&apos;t emailed. It works once, until {formatDateTime(reset.link.expires_at)}.
              </p>
            </div>
          ) : null}
          <Table aria-labelledby="team-members-title">
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Email</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Last sign-in</TableHead>
                {showActions ? (
                  <TableHead className="text-right">
                    <span className="sr-only">Actions</span>
                  </TableHead>
                ) : null}
              </TableRow>
            </TableHeader>
            <TableBody>
              {members.map((member) => (
                <TableRow key={member.id}>
                  <TableCell className="font-medium">
                    <span className="flex items-center gap-2">
                      {member.name}
                      {member.id === currentUserId ? <Badge variant="outline">You</Badge> : null}
                      {member.is_active ? null : <Badge variant="secondary">Inactive</Badge>}
                    </span>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{member.email}</TableCell>
                  <TableCell>
                    <RoleBadge role={member.role} />
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {member.last_login_at ? <RelativeTime value={member.last_login_at} /> : "Never"}
                  </TableCell>
                  {showActions ? (
                    <TableCell className="text-right">
                      {canManage(viewerRole, member, currentUserId) ? (
                        <span className="inline-flex gap-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={busyId !== null}
                            onClick={() => void act(member, "password-reset")}
                            aria-label={`Make a password reset link for ${member.name}`}
                          >
                            Reset password
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={busyId !== null}
                            onClick={() => void act(member, member.is_active ? "deactivate" : "reactivate")}
                            aria-label={`${member.is_active ? "Deactivate" : "Reactivate"} ${member.name}`}
                          >
                            {member.is_active ? "Deactivate" : "Reactivate"}
                          </Button>
                        </span>
                      ) : null}
                    </TableCell>
                  ) : null}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </section>
  );
}
