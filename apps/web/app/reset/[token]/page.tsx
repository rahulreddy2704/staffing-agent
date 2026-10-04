import type { Metadata } from "next";

import { AuthShell } from "@/components/auth/auth-shell";
import { PasswordReset } from "@/components/auth/password-reset";

export const metadata: Metadata = {
  title: "Set a new password",
  // The token is in the URL: never leak it to other origins via the Referer header.
  referrer: "no-referrer",
};

/** Public: the one-time link an owner or admin made on the Team page. */
export default async function ResetPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <AuthShell>
      <PasswordReset token={token} />
    </AuthShell>
  );
}
