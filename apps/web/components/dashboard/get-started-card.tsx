import { ArrowRight } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface StepProps {
  number: number;
  title: string;
  description: string;
  action: ReactNode;
}

function Step({ number, title, description, action }: StepProps) {
  return (
    <li className="flex gap-4 py-4 first:pt-0 last:pb-0">
      <span
        aria-hidden="true"
        className="flex size-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold"
      >
        {number}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 space-y-0.5">
          <h3 className="text-sm font-medium">{title}</h3>
          <p className="text-sm text-muted-foreground">{description}</p>
        </div>
        <div className="shrink-0">{action}</div>
      </div>
    </li>
  );
}

function StepLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Button asChild size="sm" variant="outline">
      <Link href={href}>
        {children}
        <ArrowRight data-icon="inline-end" aria-hidden="true" />
      </Link>
    </Button>
  );
}

interface GetStartedCardProps {
  canInvite: boolean;
  benchSales: boolean;
  className?: string;
}

export function GetStartedCard({ canInvite, benchSales, className }: GetStartedCardProps) {
  return (
    <section aria-labelledby="get-started-title" className={className}>
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="get-started-title">Get started</h2>
          </CardTitle>
          <CardDescription>A few steps to set up your workspace.</CardDescription>
        </CardHeader>
        <CardContent>
          <ol className="divide-y">
            <Step
              number={1}
              title="Invite your team"
              description={
                canInvite
                  ? "Add recruiters and admins so everyone works from the same workspace."
                  : "See who's on your team. Owners and admins can send invites."
              }
              action={
                <Button asChild size="sm" variant="outline">
                  <Link href="/settings/team">
                    {canInvite ? "Invite teammates" : "View team"}
                    <ArrowRight data-icon="inline-end" aria-hidden="true" />
                  </Link>
                </Button>
              }
            />
            <Step
              number={2}
              title="Import candidates"
              description="Upload resumes or a CSV export from your ATS."
              action={
                <Button asChild size="sm" variant="outline">
                  <Link href="/candidates/import">
                    Add candidates
                    <ArrowRight data-icon="inline-end" aria-hidden="true" />
                  </Link>
                </Button>
              }
            />
            <Step
              number={3}
              title="Add your first job order"
              description="Paste a job description or forward a client's email; AI reads the requirements."
              action={
                <Button asChild size="sm" variant="outline">
                  <Link href="/jobs/new">
                    New job order
                    <ArrowRight data-icon="inline-end" aria-hidden="true" />
                  </Link>
                </Button>
              }
            />
            <Step
              number={4}
              title="Set up outreach"
              description="Add your postal address (every outreach email shows it) and, optionally, a texting number."
              action={<StepLink href="/settings/outreach">Outreach settings</StepLink>}
            />
            <Step
              number={5}
              title="Connect your mailbox"
              description="Send submittals to clients and vendors from your own email address."
              action={<StepLink href="/settings/mailbox">Connect mailbox</StepLink>}
            />
            {benchSales ? (
              <Step
                number={6}
                title="Add requirement sources"
                description="Bring in C2C requirements from job boards and vendor emails for your bench."
                action={<StepLink href="/settings/sources">Add sources</StepLink>}
              />
            ) : null}
          </ol>
        </CardContent>
      </Card>
    </section>
  );
}
