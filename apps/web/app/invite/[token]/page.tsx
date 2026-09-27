import type { Metadata } from "next";

import { AuthShell } from "@/components/auth/auth-shell";
import { InviteAccept } from "@/components/auth/invite-accept";

export const metadata: Metadata = {
  title: "Accept your invite",
  // The token is in the URL: never leak it to other origins via the Referer header.
  referrer: "no-referrer",
};

interface InvitePageProps {
  params: Promise<{ token: string }>;
}

export default async function InvitePage({ params }: InvitePageProps) {
  const { token } = await params;
  return (
    <AuthShell>
      <InviteAccept token={token} />
    </AuthShell>
  );
}
