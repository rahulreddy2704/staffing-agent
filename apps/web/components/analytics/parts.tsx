import { Download } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { exportHref, type Filters, type View } from "@/lib/analytics";
import { cn } from "@/lib/utils";

/** A card with a title, a line of help and the CSV of the table inside it. */
export function Section({
  title,
  description,
  table,
  filters,
  view,
  className,
  children,
}: {
  title: string;
  description?: ReactNode;
  /** The export table name; leave out for a section with no table. */
  table?: string;
  filters: Filters;
  view: View;
  className?: string;
  children: ReactNode;
}) {
  const id = `section-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <section aria-labelledby={id} className={className}>
      <Card className="h-full">
        <CardHeader>
          <CardTitle>
            <h2 id={id}>{title}</h2>
          </CardTitle>
          {description ? <CardDescription>{description}</CardDescription> : null}
          {table ? (
            <CardAction>
              <Button asChild variant="outline" size="sm">
                <a href={exportHref(filters, table, view)} download aria-label={`Export ${title} as CSV`}>
                  <Download aria-hidden="true" />
                  CSV
                </a>
              </Button>
            </CardAction>
          ) : null}
        </CardHeader>
        <CardContent>{children}</CardContent>
      </Card>
    </section>
  );
}

export function None({ children = "Nothing in this range." }: { children?: ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}

/** A horizontal bar: `value` out of `max`, drawn with plain CSS. */
export function Bar({ value, max, className }: { value: number; max: number; className?: string }) {
  const width = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div aria-hidden="true" className="h-2 w-full overflow-hidden rounded-full bg-muted">
      <div className={cn("h-full rounded-full bg-primary", className)} style={{ width: `${width}%` }} />
    </div>
  );
}

export interface SparkPoint {
  label: string;
  value: number | null;
  /** What the bar says on hover and to a screen reader. */
  title: string;
}

/** Columns of CSS bars, one per point; a point with no value is a thin stub. */
export function Sparkline({ points, label }: { points: SparkPoint[]; label: string }) {
  const max = Math.max(0, ...points.map((point) => point.value ?? 0));
  return (
    <ol aria-label={label} className="flex h-20 items-end gap-1">
      {points.map((point) => (
        <li key={point.label} title={point.title} className="flex h-full min-w-1 flex-1 items-end">
          <span className="sr-only">{point.title}</span>
          <span
            aria-hidden="true"
            className={cn("block w-full rounded-t-sm", point.value === null ? "bg-muted" : "bg-primary")}
            style={{ height: point.value === null || max === 0 ? "4%" : `${Math.max(6, (point.value / max) * 100)}%` }}
          />
        </li>
      ))}
    </ol>
  );
}
