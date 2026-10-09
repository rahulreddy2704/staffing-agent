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
  /** Recruitment on: candidates and job orders. Off: the bench and its requirement sources. */
  recruitment: boolean;
  className?: string;
}

export function GetStartedCard({ canInvite, recruitment, className }: GetStartedCardProps) {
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
                  ? "Add your team so everyone works from the same workspace."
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
            {recruitment ? (
              <>
                <Step
                  number={2}
                  title="Import candidates"
                  description="Upload resumes or a CSV export from your ATS."
                  action={<StepLink href="/candidates/import">Add candidates</StepLink>}
                />
                <Step
                  number={3}
                  title="Add your first job order"
                  description="Paste a job description or forward a client's email; AI reads the requirements."
                  action={<StepLink href="/jobs/new">New job order</StepLink>}
                />
              </>
            ) : (
              <>
                <Step
                  number={2}
                  title="Add your consultants"
                  description="Upload resumes or a CSV, then put each consultant on the bench from the Bench page."
                  action={<StepLink href="/candidates/import">Add consultants</StepLink>}
                />
                <Step
                  number={3}
                  title="Connect a requirement source"
                  description="Vendor emails, Dice, Indeed or LinkedIn: C2C requirements arrive on their own and are matched to your bench."
                  action={<StepLink href="/settings/sources">Requirement sources</StepLink>}
                />
              </>
            )}
          </ol>
        </CardContent>
      </Card>
    </section>
  );
}
