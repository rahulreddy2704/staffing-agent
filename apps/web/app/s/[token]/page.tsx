import type { Metadata } from "next";

import { LegalFooter } from "@/components/legal/legal-footer";
import { PrescreenChat } from "@/components/prescreen/prescreen-chat";

export const metadata: Metadata = {
  // Candidates see this page, not recruiters: no product name in the title.
  title: { absolute: "Quick questions" },
  // The token is in the URL: never leak it to other origins via the Referer header.
  referrer: "no-referrer",
  robots: { index: false, follow: false },
};

/** The public pre-screen chat linked from the message after a candidate says they're interested. */
export default async function PrescreenPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <div className="min-h-svh bg-background">
      <main className="mx-auto w-full max-w-lg sm:border-x">
        <PrescreenChat token={token} />
      </main>
      <LegalFooter className="py-4" />
    </div>
  );
}
