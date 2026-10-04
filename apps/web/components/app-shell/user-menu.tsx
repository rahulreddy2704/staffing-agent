"use client";

import { ChevronsUpDown, KeyRound, LoaderCircle, LogOut } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ApiError, api } from "@/lib/api";
import { initials, roleLabel } from "@/lib/format";
import type { User } from "@/lib/types";

export function UserMenu({ user }: { user: User }) {
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function signOut() {
    setSigningOut(true);
    setError(null);
    try {
      await api<void>("/auth/logout", { method: "POST" });
    } catch (err) {
      // A 401 means the session is already gone, which is the outcome we want.
      if (!(err instanceof ApiError && err.status === 401)) {
        setError("We couldn't sign you out. Please try again.");
        setSigningOut(false);
        return;
      }
    }
    router.replace("/login");
    router.refresh();
  }

  return (
    <div className="space-y-2">
      {error ? (
        <p role="alert" className="px-2 text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" className="h-auto w-full justify-start gap-3 px-2 py-2 text-left">
            <span
              aria-hidden="true"
              className="flex size-8 shrink-0 items-center justify-center rounded-full bg-sidebar-primary text-xs font-semibold text-sidebar-primary-foreground"
            >
              {initials(user.name)}
            </span>
            <span className="min-w-0 flex-1">
              <span className="sr-only">Account menu: </span>
              <span className="block truncate text-sm font-medium">{user.name}</span>
              <span className="block truncate text-xs font-normal text-muted-foreground">{roleLabel(user.role)}</span>
            </span>
            <ChevronsUpDown className="text-muted-foreground" aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="start" className="min-w-56">
          <DropdownMenuLabel className="font-normal">
            <span className="block truncate text-sm font-medium text-foreground">{user.name}</span>
            <span className="block truncate text-xs text-muted-foreground">{user.email}</span>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem asChild>
            <Link href="/settings/account">
              <KeyRound aria-hidden="true" />
              Your account
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem
            disabled={signingOut}
            onSelect={(event) => {
              // Keep the menu open while the request runs; navigation unmounts it.
              event.preventDefault();
              void signOut();
            }}
          >
            {signingOut ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : <LogOut aria-hidden="true" />}
            {signingOut ? "Signing out…" : "Sign out"}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
