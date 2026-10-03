"use client";

import { CircleAlert, CircleCheck, Info } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { api, formErrorsFrom } from "@/lib/api";
import { formatPhone } from "@/lib/candidates";
import { hourLabel, type OutreachSettings, type OutreachSettingsUpdate } from "@/lib/outreach";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50";
const FIELDS = ["sms_number", "postal_address", "quiet_start_hour", "quiet_end_hour", "daily_limit", "weekly_limit"] as const;
type Field = (typeof FIELDS)[number];

const BACKEND_NAMES: Record<string, string> = { twilio: "Twilio", sendgrid: "SendGrid" };

/** "console" (development) logs messages instead of sending them. */
function backendNote(backend: string, what: "texts" | "emails"): string {
  return backend === "console" ? `Development: ${what} are logged, not sent.` : `Sent through ${BACKEND_NAMES[backend] ?? backend}.`;
}

function range(from: number, to: number): number[] {
  return Array.from({ length: to - from + 1 }, (_, index) => from + index);
}

function Line({ ok, children }: { ok: boolean | null; children: ReactNode }) {
  const Icon = ok === null ? Info : ok ? CircleCheck : CircleAlert;
  return (
    <li className="flex items-start gap-2">
      <Icon className={ok === null ? "mt-0.5 size-4 shrink-0 text-muted-foreground" : ok ? "mt-0.5 size-4 shrink-0 text-green-600" : "mt-0.5 size-4 shrink-0 text-amber-600"} aria-hidden="true" />
      <span>{children}</span>
    </li>
  );
}

/** What's ready to send, through what, and from which address. */
function Readiness({ settings }: { settings: OutreachSettings }) {
  return (
    <ul className="space-y-2 text-sm" aria-label="Readiness">
      <Line ok={settings.sms_ready}>
        {settings.sms_ready && settings.sms_number ? `Texting ready. Texts come from ${formatPhone(settings.sms_number)}.` : "Add a texting number to send texts."}
        <span className="block text-muted-foreground">{backendNote(settings.sms_backend, "texts")}</span>
      </Line>
      <Line ok={settings.email_ready}>
        {settings.email_ready ? "Email ready." : "Add a postal address to send email."}
        {settings.email_sender === "platform" ? <span className="block text-muted-foreground">{backendNote(settings.email_backend, "emails")}</span> : null}
      </Line>
      <Line ok={null}>
        {settings.email_sender === "mailbox" ? (
          <>Your outreach email goes from your own mailbox, {settings.email_from}.</>
        ) : (
          <>
            Your outreach email goes from {settings.email_from} under your name. To send from your own address,{" "}
            <Link href="/settings/mailbox" className="font-medium underline underline-offset-4">
              connect your mailbox
            </Link>
            .
          </>
        )}{" "}
        Replies come back to the Inbox.
      </Line>
    </ul>
  );
}

/** The agency's outreach settings. Owners and admins edit them; recruiters see them. */
export function OutreachSettingsForm({ initial, canManage }: { initial: OutreachSettings; canManage: boolean }) {
  const [settings, setSettings] = useState(initial);
  const [smsNumber, setSmsNumber] = useState(initial.sms_number ?? "");
  const [postal, setPostal] = useState(initial.postal_address ?? "");
  const [quietStart, setQuietStart] = useState(initial.quiet_start_hour);
  const [quietEnd, setQuietEnd] = useState(initial.quiet_end_hour);
  const [daily, setDaily] = useState(initial.daily_limit);
  const [weekly, setWeekly] = useState(initial.weekly_limit);
  const [pending, setPending] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<Field, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setFieldErrors({});
    setFormError(null);
    setNotice(null);
    const body: OutreachSettingsUpdate = {
      sms_number: smsNumber.trim() || null,
      postal_address: postal.trim() || null,
      quiet_start_hour: quietStart,
      quiet_end_hour: quietEnd,
      daily_limit: daily,
      weekly_limit: weekly,
    };
    try {
      const saved = await api<OutreachSettings>("/outreach/settings", { method: "PATCH", body });
      setSettings(saved);
      setSmsNumber(saved.sms_number ?? "");
      setPostal(saved.postal_address ?? "");
      setNotice("Saved.");
    } catch (err) {
      const result = formErrorsFrom(err, FIELDS);
      setFieldErrors(result.fields);
      setFormError(result.form);
    } finally {
      setPending(false);
    }
  }

  const error = (field: Field) =>
    fieldErrors[field] ? (
      <p id={`${field}-error`} className="text-sm text-destructive">
        {fieldErrors[field]}
      </p>
    ) : null;

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2>Ready to send</h2>
          </CardTitle>
          <CardDescription>Texts and emails to candidates, from a job&apos;s matches or the Inbox.</CardDescription>
        </CardHeader>
        <CardContent>
          <Readiness settings={settings} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>
            <h2>Sending rules</h2>
          </CardTitle>
          <CardDescription>{canManage ? "These apply to everyone in your agency." : "Only owners and admins can change these."}</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={save} aria-label="Outreach settings">
            <fieldset disabled={!canManage || pending} className="grid gap-5 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="sms_number">Texting number</Label>
                <Input
                  id="sms_number"
                  name="sms_number"
                  type="tel"
                  value={smsNumber}
                  onChange={(event) => setSmsNumber(event.target.value)}
                  maxLength={30}
                  placeholder="+1 512 555 0100"
                  aria-invalid={fieldErrors.sms_number ? true : undefined}
                  aria-describedby={fieldErrors.sms_number ? "sms_number-hint sms_number-error" : "sms_number-hint"}
                />
                <p id="sms_number-hint" className="text-xs text-muted-foreground">
                  The US number your texts come from{settings.sms_number ? `, saved as ${settings.sms_number}` : ""}.
                </p>
                {error("sms_number")}
              </div>
              <div className="space-y-1.5 sm:row-span-2">
                <Label htmlFor="postal_address">Postal address</Label>
                <textarea
                  id="postal_address"
                  name="postal_address"
                  value={postal}
                  onChange={(event) => setPostal(event.target.value)}
                  rows={3}
                  maxLength={300}
                  className={TEXTAREA}
                  aria-invalid={fieldErrors.postal_address ? true : undefined}
                  aria-describedby={fieldErrors.postal_address ? "postal_address-hint postal_address-error" : "postal_address-hint"}
                />
                <p id="postal_address-hint" className="text-xs text-muted-foreground">
                  Every outreach email ends with it, as the CAN-SPAM Act requires. Email stays off until it&apos;s set.
                </p>
                {error("postal_address")}
              </div>
              <fieldset className="space-y-1.5">
                <legend className="text-sm font-medium">Texting hours</legend>
                <div className="flex items-center gap-2 text-sm">
                  <Label htmlFor="quiet_start_hour" className="sr-only">
                    Texts start at
                  </Label>
                  <NativeSelect id="quiet_start_hour" value={quietStart} onChange={(event) => setQuietStart(Number(event.target.value))}>
                    {range(8, 12).map((hour) => (
                      <NativeSelectOption key={hour} value={hour}>
                        {hourLabel(hour)}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                  <span aria-hidden="true">to</span>
                  <Label htmlFor="quiet_end_hour" className="sr-only">
                    Texts stop at
                  </Label>
                  <NativeSelect id="quiet_end_hour" value={quietEnd} onChange={(event) => setQuietEnd(Number(event.target.value))}>
                    {range(17, 20).map((hour) => (
                      <NativeSelectOption key={hour} value={hour}>
                        {hourLabel(hour)}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                </div>
                <p className="text-xs text-muted-foreground">Texts only go out between these hours in each candidate&apos;s local time. The rest are held until then.</p>
                {error("quiet_start_hour")}
                {error("quiet_end_hour")}
              </fieldset>
              <fieldset className="space-y-1.5 sm:col-span-2">
                <legend className="text-sm font-medium">Limits per candidate</legend>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <NativeSelect id="daily_limit" aria-label="Messages per day" value={daily} onChange={(event) => setDaily(Number(event.target.value))}>
                    {range(1, 10).map((value) => (
                      <NativeSelectOption key={value} value={value}>
                        {value}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                  <span>a day,</span>
                  <NativeSelect id="weekly_limit" aria-label="Messages per week" value={weekly} onChange={(event) => setWeekly(Number(event.target.value))}>
                    {range(1, 30).map((value) => (
                      <NativeSelectOption key={value} value={value}>
                        {value}
                      </NativeSelectOption>
                    ))}
                  </NativeSelect>
                  <span>a week</span>
                </div>
                <p className="text-xs text-muted-foreground">Messages you start. Replies to a candidate who wrote in don&apos;t count.</p>
                {error("daily_limit")}
                {error("weekly_limit")}
              </fieldset>
            </fieldset>
            {canManage ? (
              <div className="mt-5 space-y-3">
                <FormAlert message={formError} />
                {notice ? (
                  <p role="status" className="text-sm text-green-700 dark:text-green-500">
                    {notice}
                  </p>
                ) : null}
                <SubmitButton pending={pending} pendingLabel="Saving…">
                  Save settings
                </SubmitButton>
              </div>
            ) : null}
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
