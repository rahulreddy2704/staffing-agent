import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { SignupForm } from "@/components/auth/signup-form";
import { DEFAULT_APP_PATH } from "@/lib/constants";
import { getSessionOrNull } from "@/lib/server-api";

export const metadata: Metadata = { title: "Create your workspace" };

// Checks the session on every request; never prerendered, so builds don't need the API.
export const dynamic = "force-dynamic";

export default async function SignupPage() {
  const session = await getSessionOrNull();
  if (session) redirect(DEFAULT_APP_PATH);

  return <SignupForm />;
}
