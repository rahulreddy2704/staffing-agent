import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { MailboxForm } from "@/components/settings/mailbox-form";
import { getSession, serverApi } from "@/lib/server-api";
import type { Mailbox } from "@/lib/submissions";

export const metadata: Metadata = { title: "Mailbox" };

export default async function MailboxPage() {
  const session = await getSession();
  if (!session) redirect("/login");
  const { mailbox } = await serverApi<{ mailbox: Mailbox | null }>("/me/mailbox");

  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Mailbox" description="Where your vendor emails come from when you apply a consultant by email." />
      <MailboxForm initial={mailbox} defaultName={session.user.name} defaultEmail={session.user.email} />
    </div>
  );
}
