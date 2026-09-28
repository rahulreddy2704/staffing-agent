import { redirect } from "next/navigation";

import { DEFAULT_APP_PATH } from "@/lib/constants";

// proxy.ts already redirects "/", this is a fallback if it is bypassed.
export default function Home() {
  redirect(DEFAULT_APP_PATH);
}
