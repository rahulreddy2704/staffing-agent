import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { ChangePasswordForm } from "@/components/settings/change-password-form";
import { TwoStepForm } from "@/components/settings/two-step-form";
import { getSession } from "@/lib/server-api";

export const metadata: Metadata = { title: "Your account" };

export default async function AccountPage() {
  const session = await getSession();
  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Your account" description="Change the password you sign in with." />
      <ChangePasswordForm />
      <TwoStepForm enabled={session?.user.mfa_enabled ?? false} />
    </div>
  );
}
