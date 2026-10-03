"use client";

import { CircleCheck, CircleAlert } from "lucide-react";
import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { RelativeTime } from "@/components/relative-time";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import { MAILBOX_PRESETS, presetFor, type Mailbox, type MailboxPresetId, type MailboxSecurity } from "@/lib/submissions";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

/** The recruiter's own outgoing mailbox, used to email vendors (BS5 email apply). */
export function MailboxForm({ initial, defaultName, defaultEmail }: { initial: Mailbox | null; defaultName: string; defaultEmail: string }) {
  const [mailbox, setMailbox] = useState(initial);
  const [preset, setPreset] = useState<MailboxPresetId>(initial ? presetFor(initial.smtp_host) : "gmail");
  const [fromName, setFromName] = useState(initial?.from_name ?? defaultName);
  const [fromEmail, setFromEmail] = useState(initial?.from_email ?? defaultEmail);
  const [host, setHost] = useState(initial?.smtp_host ?? "smtp.gmail.com");
  const [port, setPort] = useState(String(initial?.smtp_port ?? 465));
  const [security, setSecurity] = useState<MailboxSecurity>(initial?.security ?? "ssl");
  const [username, setUsername] = useState(initial?.username ?? "");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"save" | "test" | "remove" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function choosePreset(id: MailboxPresetId) {
    setPreset(id);
    const chosen = MAILBOX_PRESETS.find((item) => item.id === id);
    if (chosen && chosen.host) {
      setHost(chosen.host);
      setPort(String(chosen.port));
      setSecurity(chosen.security);
    }
  }

  async function run(kind: "save" | "test" | "remove", action: () => Promise<void>) {
    setBusy(kind);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(null);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run("save", async () => {
      const saved = await api<Mailbox>("/me/mailbox", {
        method: "PUT",
        body: {
          from_name: fromName.trim() || null,
          from_email: fromEmail.trim(),
          smtp_host: host.trim(),
          smtp_port: Number(port),
          security,
          username: (username || fromEmail).trim(),
          password: password || null,
        },
      });
      setMailbox(saved);
      setPassword("");
      setNotice("Connected. Your emails to vendors and candidates now go out from this mailbox.");
    });
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Your mailbox</CardTitle>
        <CardDescription>
          Vendor emails and candidate outreach go out from your own address. Vendors reply to your inbox; candidates&apos; replies come back to the StaffPilot Inbox. For Gmail, turn on 2-Step Verification and create an app password; your usual password
          won&apos;t work.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {mailbox ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-muted/40 p-3 text-sm" role="status">
            <span className="flex items-center gap-2">
              {mailbox.last_error ? <CircleAlert className="size-4 text-destructive" aria-hidden="true" /> : <CircleCheck className="size-4 text-green-600" aria-hidden="true" />}
              {mailbox.last_error ? (
                <>Last check failed: {mailbox.last_error}</>
              ) : (
                <>
                  Sending as {mailbox.from_email}
                  {mailbox.verified_at ? (
                    <>
                      {" · checked "}
                      <RelativeTime value={mailbox.verified_at} />
                    </>
                  ) : null}
                </>
              )}
            </span>
            <span className="flex gap-2">
              <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => run("test", async () => setMailbox(await api<Mailbox>("/me/mailbox/test", { method: "POST" })))}>
                Test connection
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={busy !== null}
                onClick={() =>
                  run("remove", async () => {
                    await api("/me/mailbox", { method: "DELETE" });
                    setMailbox(null);
                    setNotice("Disconnected.");
                  })
                }
              >
                Disconnect
              </Button>
            </span>
          </div>
        ) : null}

        <form onSubmit={save} className="grid gap-4 sm:grid-cols-2" aria-label="Mailbox settings">
          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="mailbox-provider">Provider</Label>
            <NativeSelect id="mailbox-provider" className="w-full" value={preset} onChange={(event) => choosePreset(event.target.value as MailboxPresetId)}>
              {MAILBOX_PRESETS.map((item) => (
                <NativeSelectOption key={item.id} value={item.id}>
                  {item.label}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mailbox-from-name">Your name</Label>
            <Input id="mailbox-from-name" value={fromName} onChange={(event) => setFromName(event.target.value)} maxLength={200} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mailbox-from-email">Email address</Label>
            <Input id="mailbox-from-email" type="email" value={fromEmail} onChange={(event) => setFromEmail(event.target.value)} required maxLength={320} />
          </div>
          {preset === "custom" ? (
            <>
              <div className="space-y-1.5">
                <Label htmlFor="mailbox-host">SMTP server</Label>
                <Input id="mailbox-host" value={host} onChange={(event) => setHost(event.target.value)} required maxLength={253} placeholder="smtp.example.com" />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="space-y-1.5">
                  <Label htmlFor="mailbox-port">Port</Label>
                  <Input id="mailbox-port" type="number" min={1} max={65535} value={port} onChange={(event) => setPort(event.target.value)} required />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="mailbox-security">Security</Label>
                  <NativeSelect id="mailbox-security" className="w-full" value={security} onChange={(event) => setSecurity(event.target.value as MailboxSecurity)}>
                    <NativeSelectOption value="ssl">SSL</NativeSelectOption>
                    <NativeSelectOption value="starttls">STARTTLS</NativeSelectOption>
                  </NativeSelect>
                </div>
              </div>
            </>
          ) : null}
          <div className="space-y-1.5">
            <Label htmlFor="mailbox-username">Username</Label>
            <Input id="mailbox-username" value={username} onChange={(event) => setUsername(event.target.value)} maxLength={320} placeholder={fromEmail || "Usually your email address"} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mailbox-password">{preset === "gmail" ? "App password" : "Password"}</Label>
            <Input
              id="mailbox-password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required={!mailbox}
              maxLength={500}
              placeholder={mailbox?.has_password ? "Saved (leave blank to keep)" : undefined}
            />
          </div>
          <div className="space-y-3 sm:col-span-2">
            <FormAlert message={error} />
            {notice ? (
              <p role="status" className="text-sm text-green-700 dark:text-green-500">
                {notice}
              </p>
            ) : null}
            <SubmitButton pending={busy === "save"} pendingLabel="Signing in…" disabled={busy !== null}>
              {mailbox ? "Save and test" : "Connect mailbox"}
            </SubmitButton>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
