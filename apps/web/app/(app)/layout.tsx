import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { AppShell } from "@/components/app-shell/app-shell";
import { LegalFooter } from "@/components/legal/legal-footer";
import { getSession } from "@/lib/server-api";

// Every signed-in page checks the session at request time; nothing here is prerendered.
export const dynamic = "force-dynamic";

export default async function AppLayout({ children }: { children: ReactNode }) {
  // GET /auth/me with the forwarded sp_session cookie. null means no cookie or a 401.
  const session = await getSession();
  if (!session) redirect("/login");

  return (
    <AppShell user={session.user} agency={session.agency} footer={<LegalFooter />}>
      {children}
    </AppShell>
  );
}
