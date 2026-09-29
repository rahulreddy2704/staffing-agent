"use client";

import { Armchair } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormAlert } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import type { Agency } from "@/lib/types";

/** Owners and admins turn the Bench Sales section on or off for the whole agency. */
export function BenchSalesCard({ agency }: { agency: Agency }) {
  const router = useRouter();
  const [enabled, setEnabled] = useState(agency.bench_sales_enabled);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    setPending(true);
    setError(null);
    try {
      const saved = await api<Agency>("/agency/settings", { method: "PATCH", body: { bench_sales_enabled: !enabled } });
      setEnabled(saved.bench_sales_enabled);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="bench-sales-title">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Armchair className="size-4" aria-hidden="true" />
            <h2 id="bench-sales-title">Bench Sales</h2>
          </CardTitle>
          <CardDescription>
            Market your own consultants to C2C requirements: the Bench page and, later, requirement feeds and submissions.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center justify-between gap-3">
          <FormAlert message={error} />
          <p className="text-sm" role="status">
            Bench Sales is <span className="font-medium">{enabled ? "on" : "off"}</span> for {agency.name}.
          </p>
          <Button variant="outline" onClick={toggle} disabled={pending}>
            {enabled ? "Turn off Bench Sales" : "Turn on Bench Sales"}
          </Button>
        </CardContent>
      </Card>
    </section>
  );
}
