"use client";

import {
  Armchair,
  BellRing,
  CalendarDays,
  BriefcaseBusiness,
  Building,
  ClipboardList,
  FileCheck,
  Inbox,
  LayoutDashboard,
  ChartColumn,
  ListChecks,
  Send,
  Sun,
  Settings,
  TrendingUp,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { UserMenu } from "@/components/app-shell/user-menu";
import { FollowUpCount } from "@/components/nudges/follow-up-count";
import { canUseRecruiting, personNoun } from "@/lib/access";
import { APP_NAME } from "@/lib/constants";
import type { Agency, User } from "@/lib/types";
import { cn } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Path prefix that marks the item active (defaults to href). */
  match?: string;
  /** Shown only while Recruitment is on, and only to roles that may use it. */
  recruiting?: boolean;
}

const NAV_ITEMS: readonly NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/onboarding", label: "Setup", icon: ListChecks },
  { href: "/jobs", label: "Jobs", icon: BriefcaseBusiness, recruiting: true },
  { href: "/candidates", label: "Candidates", icon: Users },
  { href: "/submittals", label: "Submittals", icon: FileCheck, recruiting: true },
  { href: "/interviews", label: "Interviews", icon: CalendarDays, recruiting: true },
  { href: "/reactivation", label: "Reactivation", icon: Users, recruiting: true },
  { href: "/inbox", label: "Inbox", icon: Inbox, recruiting: true },
  { href: "/analytics", label: "Analytics", icon: TrendingUp, recruiting: true },
  { href: "/follow-ups", label: "Follow-ups", icon: BellRing, recruiting: true },
  { href: "/settings/team", label: "Settings", icon: Settings, match: "/settings" },
];

/** The Bench Sales section. */
const BENCH_ITEMS: readonly NavItem[] = [
  { href: "/bench/my-day", label: "My day", icon: Sun },
  { href: "/bench", label: "Bench", icon: Armchair },
  { href: "/bench/hotlists", label: "Hotlists", icon: ListChecks },
  { href: "/requirements", label: "Requirements", icon: ClipboardList },
  { href: "/submissions", label: "Submissions", icon: Send },
  { href: "/bench/dashboard", label: "Bench dashboard", icon: ChartColumn },
];

function matches(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

const ALL_PREFIXES = [...NAV_ITEMS, ...BENCH_ITEMS].map((item) => item.match ?? item.href);

/** Active when its prefix matches and no longer prefix does (/bench/hotlists isn't /bench). */
function isActive(pathname: string, prefix: string): boolean {
  return matches(pathname, prefix) && !ALL_PREFIXES.some((other) => other.length > prefix.length && matches(pathname, other));
}

interface SidebarContentProps {
  user: User;
  agency: Agency;
  /** Called after a nav link is clicked (closes the mobile sheet). */
  onNavigate?: () => void;
  /** "sheet" leaves room for the sheet's close button. */
  variant?: "sidebar" | "sheet";
}

export function SidebarContent({ user, agency, onNavigate, variant = "sidebar" }: SidebarContentProps) {
  const pathname = usePathname();
  const recruiting = canUseRecruiting(user, agency);
  const items = NAV_ITEMS.filter((item) => recruiting || !item.recruiting)
    .map((item) => (item.href === "/candidates" && personNoun(agency) === "consultant" ? { ...item, label: "Consultants" } : item));

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Workspace header. A future org switcher will replace this block. */}
      <div
        className={cn(
          "flex h-16 shrink-0 items-center gap-3 border-b border-sidebar-border px-4",
          variant === "sheet" && "pr-12",
        )}
      >
        <span
          aria-hidden="true"
          className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground"
        >
          <Building className="size-4" />
        </span>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold" title={agency.name}>
            {agency.name}
          </p>
          <p className="truncate text-xs text-muted-foreground">{APP_NAME}</p>
        </div>
      </div>

      <nav aria-label="Main" className="min-h-0 flex-1 overflow-y-auto p-3">
        <ul className="space-y-1">
          {items.map((item) => (
            <NavLink key={item.href} item={item} pathname={pathname} onNavigate={onNavigate} />
          ))}
        </ul>
        {agency.bench_sales_enabled ? (
          <div className="mt-5">
            <p id="nav-bench-sales" className="px-3 pb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">
              Bench Sales
            </p>
            <ul className="space-y-1" aria-labelledby="nav-bench-sales">
              {BENCH_ITEMS.map((item) => (
                <NavLink key={item.href} item={item} pathname={pathname} onNavigate={onNavigate} />
              ))}
            </ul>
          </div>
        ) : null}
      </nav>

      <div className="shrink-0 border-t border-sidebar-border p-3">
        <UserMenu user={user} />
      </div>
    </div>
  );
}

function NavLink({ item, pathname, onNavigate }: { item: NavItem; pathname: string; onNavigate?: () => void }) {
  const active = isActive(pathname, item.match ?? item.href);
  const Icon = item.icon;
  return (
    <li>
      <Link
        href={item.href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors outline-none focus-visible:ring-3 focus-visible:ring-sidebar-ring/50",
          active
            ? "bg-sidebar-accent text-sidebar-accent-foreground"
            : "text-sidebar-foreground/75 hover:bg-sidebar-accent/70 hover:text-sidebar-accent-foreground",
        )}
      >
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        {item.label}
        {item.href === "/follow-ups" ? <FollowUpCount /> : null}
      </Link>
    </li>
  );
}
