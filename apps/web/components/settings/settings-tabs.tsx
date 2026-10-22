"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const TABS = [
  { href: "/settings/team", label: "Team" },
  { href: "/onboarding", label: "Setup" },
  { href: "/settings/sources", label: "Requirement sources" },
  { href: "/settings/outreach", label: "Outreach", recruiting: true },
  { href: "/settings/prescreen", label: "Pre-screen", recruiting: true },
  { href: "/settings/submittals", label: "Submittals", recruiting: true },
  { href: "/settings/follow-ups", label: "Follow-ups", recruiting: true },
  { href: "/settings/billing", label: "Billing" },
  { href: "/settings/branding", label: "Agency profile" },
  { href: "/settings/ats", label: "ATS", recruiting: true },
  { href: "/settings/calendar", label: "Calendar", recruiting: true },
  { href: "/settings/mailbox", label: "Mailbox" },
  { href: "/settings/extension", label: "Chrome extension" },
  { href: "/settings/account", label: "Your account" },
];

/** The settings pages' navigation, shown above each one. `recruiting` is whether this user may use Recruitment. */
export function SettingsTabs({ recruiting }: { recruiting: boolean }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Settings" className="border-b">
      <ul className="-mb-px flex gap-4 overflow-x-auto">
        {TABS.filter((tab) => recruiting || !tab.recruiting).map((tab) => {
          const active = pathname === tab.href || pathname.startsWith(`${tab.href}/`);
          return (
            <li key={tab.href}>
              <Link
                href={tab.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "inline-block border-b-2 px-1 pb-2 text-sm font-medium whitespace-nowrap transition-colors",
                  active ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
