"use client";

import { Menu } from "lucide-react";
import { useState, type ReactNode } from "react";

import { SidebarContent } from "@/components/app-shell/sidebar-content";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import type { Agency, User } from "@/lib/types";

interface AppShellProps {
  user: User;
  agency: Agency;
  children: ReactNode;
  /** Rendered by the server layout (legal links read server-side settings). */
  footer?: ReactNode;
}

/** Signed-in chrome: fixed sidebar on desktop, top bar + sheet on mobile. */
export function AppShell({ user, agency, children, footer }: AppShellProps) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <div className="min-h-svh bg-muted/40">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:shadow-md focus:ring-3 focus:ring-ring/50 focus:outline-none"
      >
        Skip to content
      </a>

      <aside
        aria-label="Sidebar"
        className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-sidebar-border bg-sidebar text-sidebar-foreground md:flex md:flex-col"
      >
        <SidebarContent user={user} agency={agency} />
      </aside>

      <div className="flex min-h-svh flex-col md:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b bg-background px-4 md:hidden">
          <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="Open navigation">
                <Menu aria-hidden="true" />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-72 gap-0 bg-sidebar p-0 text-sidebar-foreground">
              <SheetHeader className="sr-only">
                <SheetTitle>Navigation</SheetTitle>
                <SheetDescription>Main navigation for {agency.name}</SheetDescription>
              </SheetHeader>
              <SidebarContent
                user={user}
                agency={agency}
                variant="sheet"
                onNavigate={() => setMobileNavOpen(false)}
              />
            </SheetContent>
          </Sheet>
          <span className="truncate text-sm font-semibold">{agency.name}</span>
        </header>

        <main id="main-content" tabIndex={-1} className="flex-1 px-4 py-6 outline-none sm:px-6 md:px-8 md:py-8">
          <div className="mx-auto w-full max-w-5xl">{children}</div>
        </main>
        <div className="px-4 pb-6 sm:px-6 md:px-8">{footer}</div>
      </div>
    </div>
  );
}
