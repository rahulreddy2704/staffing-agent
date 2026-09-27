import { RelativeTime } from "@/components/relative-time";
import { RoleBadge } from "@/components/team/badges";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { User } from "@/lib/types";

interface MembersCardProps {
  members: User[];
  currentUserId: string;
}

export function MembersCard({ members, currentUserId }: MembersCardProps) {
  const now = Date.now();
  const summary =
    members.length === 1 ? "1 person has access to this workspace." : `${members.length} people have access to this workspace.`;

  return (
    <section aria-labelledby="team-members-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="team-members-title">Team members</h2>
          </CardTitle>
          <CardDescription>{summary}</CardDescription>
        </CardHeader>
        <CardContent>
          <Table aria-labelledby="team-members-title">
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Email</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Last sign-in</TableHead>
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
                    {member.last_login_at ? <RelativeTime value={member.last_login_at} now={now} /> : "Never"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </section>
  );
}
