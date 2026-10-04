import type { ReactNode } from "react";

import { BrandMark } from "@/components/brand-mark";
import { LegalFooter } from "@/components/legal/legal-footer";
import { APP_NAME } from "@/lib/constants";

/** Centered layout shared by login, signup and the public invite page. */
export function AuthShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-muted px-4 py-10 sm:px-6">
      <div className="flex items-center gap-2 text-base font-semibold tracking-tight">
        <BrandMark />
        <span>{APP_NAME}</span>
      </div>
      <main className="w-full max-w-md">{children}</main>
      <LegalFooter />
    </div>
  );
}
