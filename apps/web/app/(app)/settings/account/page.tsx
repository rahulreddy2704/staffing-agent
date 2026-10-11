import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { ChangePasswordForm } from "@/components/settings/change-password-form";

export const metadata: Metadata = { title: "Your account" };

export default function AccountPage() {
  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Your account" description="Change the password you sign in with." />
      <ChangePasswordForm />
    </div>
  );
}
