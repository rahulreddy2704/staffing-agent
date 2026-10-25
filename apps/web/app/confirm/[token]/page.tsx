import type { Metadata } from "next";

import { ConsultantQuestions } from "@/components/confirmations/consultant-questions";

export const metadata: Metadata = {
  title: { absolute: "Quick questions" },
  referrer: "no-referrer",
  robots: { index: false, follow: false },
};

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <main className="mx-auto min-h-svh w-full max-w-lg space-y-6 px-4 py-12">
      <ConsultantQuestions token={token} />
    </main>
  );
}
