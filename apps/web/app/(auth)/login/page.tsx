import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { Guarantees } from "@/components/auth/guarantees";
import { LoginForm } from "@/components/auth/login-form";
import { DEFAULT_APP_PATH } from "@/lib/constants";
import { safeNextPath } from "@/lib/redirect";
import { getSessionOrNull } from "@/lib/server-api";

export const metadata: Metadata = { title: "Sign in" };

// Checks the session on every request; never prerendered, so builds don't need the API.
export const dynamic = "force-dynamic";

interface LoginPageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function LoginPage({ searchParams }: LoginPageProps) {
  const [params, session] = await Promise.all([searchParams, getSessionOrNull()]);
  if (session) redirect(DEFAULT_APP_PATH);

  const next = typeof params.next === "string" ? params.next : undefined;
  return (
    <>
      <LoginForm nextPath={safeNextPath(next)} />
      <Guarantees />
    </>
  );
}
