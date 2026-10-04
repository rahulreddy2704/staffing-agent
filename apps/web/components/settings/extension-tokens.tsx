"use client";

import { Copy, PlugZap } from "lucide-react";
import { useState } from "react";

import { DateTime } from "@/components/date-time";
import { FormAlert } from "@/components/form";
import { RelativeTime } from "@/components/relative-time";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import type { ExtensionToken, ExtensionTokenCreated } from "@/lib/submissions";

interface ChromeRuntime {
  sendMessage(extensionId: string, message: unknown, callback: (reply: unknown) => void): void;
  lastError?: { message?: string };
}

/** chrome.runtime when this page runs in Chrome with an extension that lists our origin. */
function chromeRuntime(): ChromeRuntime | undefined {
  return (window as unknown as { chrome?: { runtime?: ChromeRuntime } }).chrome?.runtime;
}

function handOver(extensionId: string, token: string): Promise<boolean> {
  const runtime = chromeRuntime();
  if (!runtime?.sendMessage) return Promise.resolve(false);
  return new Promise((resolve) => {
    try {
      runtime.sendMessage(extensionId, { type: "staffpilot:connect", token, portalOrigin: window.location.origin }, (reply) => {
        resolve(!runtime.lastError && typeof reply === "object" && reply !== null && (reply as { ok?: boolean }).ok === true);
      });
    } catch {
      resolve(false);
    }
  });
}

/**
 * Tokens the Chrome extension signs in with. Opened from the extension ("?connect=<id>"), it
 * makes a token and hands it straight to that extension; otherwise the token is shown once to
 * paste into the extension's popup.
 */
export function ExtensionTokens({ initial, connectTo }: { initial: ExtensionToken[]; connectTo: string | null }) {
  const [tokens, setTokens] = useState(initial);
  const [shown, setShown] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function create() {
    setBusy(true);
    setError(null);
    setShown(null);
    try {
      const created = await api<ExtensionTokenCreated>("/me/extension-tokens", { method: "POST", body: { label: connectTo ? "Chrome extension" : "Pasted into the extension" } });
      setTokens((current) => [created, ...current]);
      if (connectTo && (await handOver(connectTo, created.token))) setConnected(true);
      else setShown(created.token);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function revoke(token: ExtensionToken) {
    setError(null);
    try {
      await api(`/me/extension-tokens/${encodeURIComponent(token.id)}`, { method: "DELETE" });
      setTokens((current) => current.filter((item) => item.id !== token.id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>{connectTo ? "Connect the StaffPilot extension" : "Chrome extension"}</CardTitle>
          <CardDescription>
            The extension fills application forms on Dice and Greenhouse with a prepared consultant and attaches the resume. It never submits: you review the form and click the
            site&apos;s own Submit button, then confirm in the extension.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {connected ? (
            <p role="status" className="text-sm font-medium text-green-700 dark:text-green-500">
              The extension is connected. You can close this tab.
            </p>
          ) : (
            <Button onClick={create} disabled={busy}>
              <PlugZap aria-hidden="true" />
              {connectTo ? "Connect extension" : "Create a token"}
            </Button>
          )}
          {shown ? (
            <div className="space-y-2 rounded-md border p-3 text-sm">
              <p>Paste this token into the extension&apos;s popup. It&apos;s shown only once.</p>
              <div className="flex items-center gap-2">
                <code className="min-w-0 flex-1 truncate rounded bg-muted px-2 py-1 font-mono text-xs" aria-label="Extension token">
                  {shown}
                </code>
                <Button size="sm" variant="outline" onClick={() => void navigator.clipboard?.writeText(shown)}>
                  <Copy aria-hidden="true" />
                  Copy
                </Button>
              </div>
            </div>
          ) : null}
          <FormAlert message={error} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Connected extensions</CardTitle>
          <CardDescription>Each token works for 90 days. Revoke one you no longer use; that browser is disconnected at once.</CardDescription>
        </CardHeader>
        <CardContent>
          {tokens.length === 0 ? (
            <p className="text-sm text-muted-foreground">None yet.</p>
          ) : (
            <ul className="divide-y" aria-label="Extension tokens">
              {tokens.map((token) => (
                <li key={token.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div className="min-w-0">
                    <p className="truncate font-medium">
                      {token.label} <span className="font-mono text-xs text-muted-foreground">{token.token_prefix}…</span>
                    </p>
                    <p className="text-muted-foreground">
                      {token.last_used_at ? (
                        <>
                          Last used <RelativeTime value={token.last_used_at} />
                        </>
                      ) : (
                        "Not used yet"
                      )}
                      {" · expires "}
                      <DateTime value={token.expires_at} />
                    </p>
                  </div>
                  <Button size="sm" variant="ghost" onClick={() => revoke(token)} aria-label={`Revoke ${token.label}`}>
                    Revoke
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
