import type { Metadata } from "next";

import { PageHeader } from "@/components/page-header";
import { ExtensionTokens } from "@/components/settings/extension-tokens";
import { serverApi } from "@/lib/server-api";
import type { ExtensionToken } from "@/lib/submissions";

export const metadata: Metadata = { title: "Chrome extension" };

// Chrome extension ids are 32 letters a–p.
const EXTENSION_ID = /^[a-p]{32}$/;

export default async function ExtensionPage({ searchParams }: { searchParams: Promise<{ connect?: string | string[] }> }) {
  const { connect } = await searchParams;
  const connectTo = typeof connect === "string" && EXTENSION_ID.test(connect) ? connect : null;
  const tokens = await serverApi<{ items: ExtensionToken[] }>("/me/extension-tokens");

  return (
    <div className="space-y-8">
      <PageHeader eyebrow="Settings" title="Chrome extension" description="Fill application forms with a prepared consultant, then submit them yourself." />
      <ExtensionTokens initial={tokens.items} connectTo={connectTo} />
    </div>
  );
}
