import { Compass } from "lucide-react";

import { cn } from "@/lib/utils";

/** Placeholder logo mark for the working brand name. Decorative only. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground",
        className,
      )}
    >
      <Compass className="size-4" />
    </span>
  );
}
