import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { SettingsTabs } from "@/components/settings/settings-tabs";
import { canUseRecruiting } from "@/lib/access";
import { getSession } from "@/lib/server-api";

export default async function SettingsLayout({ children }: { children: ReactNode }) {
  // Shares the app layout's /auth/me call (React cache).
  const session = await getSession();
  if (!session) redirect("/login");

  return (
    <div className="space-y-6">
      <SettingsTabs recruiting={canUseRecruiting(session.user, session.agency)} />
      {children}
    </div>
  );
}
