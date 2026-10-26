"use client";

import { ChevronLeft } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";

// Back uses browser history; a fresh tab with no history goes to the parent path.
// ponytail: history.length > 1 also counts earlier sites in the tab; add a same-origin check if that bites.
export function BackChevron() {
  const router = useRouter();
  const pathname = usePathname();

  function goBack() {
    if (window.history.length > 1) router.back();
    else router.push(`/${pathname.split("/").filter(Boolean).slice(0, -1).join("/")}`);
  }

  // 32px box = the H1's line height (text-2xl), so the chevron centres on the title's first line.
  return (
    <Button type="button" variant="ghost" size="icon-sm" aria-label="Back" onClick={goBack} className="shrink-0">
      <ChevronLeft aria-hidden="true" />
    </Button>
  );
}
