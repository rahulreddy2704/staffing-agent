import type { Metadata } from "next";
import { LegalFooter } from "@/components/legal/legal-footer";
import { CandidateBooking } from "@/components/scheduling/candidate-booking";

export const metadata: Metadata = {
  title: { absolute: "Your interview" }, referrer: "no-referrer",
  robots: { index: false, follow: false },
};

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <div className="min-h-svh bg-background"><main className="mx-auto w-full max-w-xl p-4"><CandidateBooking token={token} /></main><LegalFooter className="py-4" /></div>;
}
