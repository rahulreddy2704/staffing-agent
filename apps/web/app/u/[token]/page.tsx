import type { Metadata } from "next";

import { LegalFooter } from "@/components/legal/legal-footer";
import { Unsubscribe } from "@/components/outreach/unsubscribe";

export const metadata: Metadata = {
  // Candidates see this page, not recruiters: no product name in the title.
  title: { absolute: "Unsubscribe" },
  // The token is in the URL: never leak it to other origins via the Referer header.
  referrer: "no-referrer",
};

/** The public unsubscribe page linked from every outreach email (outside the signed-in app). */
export default async function UnsubscribePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-6 bg-muted px-4 py-10 sm:px-6">
      <main className="w-full max-w-md">
        <Unsubscribe token={token} />
      </main>
      <LegalFooter />
    </div>
  );
}
