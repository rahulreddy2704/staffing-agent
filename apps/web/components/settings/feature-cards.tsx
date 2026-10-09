"use client";

import { Armchair, BriefcaseBusiness, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormAlert } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import type { Agency } from "@/lib/types";

interface FeatureCardProps {
  agency: Agency;
  /** The agency setting this card switches. */
  field: "bench_sales_enabled" | "recruitment_enabled";
  name: string;
  icon: LucideIcon;
  description: string;
}

/** Owners and admins turn a section of the app on or off for the whole agency. */
function FeatureCard({ agency, field, name, icon: Icon, description }: FeatureCardProps) {
  const router = useRouter();
  const [enabled, setEnabled] = useState(agency[field]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const titleId = `${field}-title`;

  async function toggle() {
    setPending(true);
    setError(null);
    try {
      const saved = await api<Agency>("/agency/settings", { method: "PATCH", body: { [field]: !enabled } });
      setEnabled(saved[field]);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby={titleId}>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Icon className="size-4" aria-hidden="true" />
            <h2 id={titleId}>{name}</h2>
          </CardTitle>
          <CardDescription>{description}</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center justify-between gap-3">
          <FormAlert message={error} />
          <p className="text-sm" role="status">
            {name} is <span className="font-medium">{enabled ? "on" : "off"}</span> for {agency.name}.
          </p>
          <Button variant="outline" onClick={toggle} disabled={pending}>
            {enabled ? `Turn off ${name}` : `Turn on ${name}`}
          </Button>
        </CardContent>
      </Card>
    </section>
  );
}

export function BenchSalesCard({ agency }: { agency: Agency }) {
  return (
    <FeatureCard
      agency={agency}
      field="bench_sales_enabled"
      name="Bench Sales"
      icon={Armchair}
      description="Market your own consultants to C2C requirements: the Bench page and, later, requirement feeds and submissions."
    />
  );
}

export function RecruitmentCard({ agency }: { agency: Agency }) {
  return (
    <FeatureCard
      agency={agency}
      field="recruitment_enabled"
      name="Recruitment"
      icon={BriefcaseBusiness}
      description="Client job orders: Jobs, the Inbox, outreach, pre-screens and submittals. While it is off those pages and their API routes are closed, and the agency sends no new texts or pre-screen links."
    />
  );
}
