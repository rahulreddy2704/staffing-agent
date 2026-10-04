import Link from "next/link";
import type { ReactNode } from "react";

import { BrandMark } from "@/components/brand-mark";
import { LegalFooter } from "@/components/legal/legal-footer";
import { APP_NAME } from "@/lib/constants";

/** Public legal page (no sign-in): brand, the draft banner, the text and the footer. */
export function LegalPage({ title, updated, children }: { title: string; updated: string; children: ReactNode }) {
  return (
    <div className="min-h-svh bg-muted px-4 py-10 sm:px-6">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-6">
        <Link href="/login" className="flex items-center gap-2 text-base font-semibold tracking-tight">
          <BrandMark />
          <span>{APP_NAME}</span>
        </Link>
        <p
          role="note"
          className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-950"
        >
          DRAFT TEMPLATE: replace with text reviewed by your counsel.
        </p>
        <main className="rounded-xl border bg-background px-5 py-6 sm:px-8">
          <article className="flex flex-col gap-4 text-sm leading-6 [&_h2]:mt-4 [&_h2]:text-base [&_h2]:font-semibold [&_ul]:list-disc [&_ul]:space-y-1 [&_ul]:pl-5">
            <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
            <p className="text-muted-foreground">Last updated: {updated}</p>
            {children}
          </article>
        </main>
        <LegalFooter />
      </div>
    </div>
  );
}

/** "email us at x" when SUPPORT_EMAIL is set, otherwise a neutral fallback. */
export function SupportContact({ email }: { email: string | null }) {
  if (!email) return <>the support contact your agency was given</>;
  return (
    <a href={`mailto:${email}`} className="font-medium underline underline-offset-4">
      {email}
    </a>
  );
}
