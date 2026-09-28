"use client";

import { Mail } from "lucide-react";
import { useState } from "react";

import { CopyField } from "@/components/team/copy-field";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import type { IntakeAddress } from "@/lib/types";

/** The agency's forwarding address for job orders; owners and admins can replace it. */
export function IntakeAddressCard({ initial, canRotate }: { initial: IntakeAddress; canRotate: boolean }) {
  const [intake, setIntake] = useState(initial);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function rotate() {
    if (!window.confirm("Replace the address? Email sent to the current one will be ignored.")) return;
    setPending(true);
    setMessage(null);
    try {
      setIntake(await api<IntakeAddress>("/intake-address/rotate", { method: "POST" }));
      setMessage("New address ready. Update any forwarding rules that use the old one.");
    } catch (err) {
      setMessage(err instanceof ApiError ? err.message : "Couldn't replace the address.");
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="intake-address-title">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Mail className="size-4" aria-hidden="true" />
            <h2 id="intake-address-title">Forward job orders by email</h2>
          </CardTitle>
          <CardDescription>
            Forward a client&apos;s email, or have clients send job orders here. Each becomes a draft job; nothing goes
            live until someone on your team activates it.
          </CardDescription>
        </CardHeader>
        <CardContent className="gap-3">
          <CopyField id="intake-address" label="Your agency's address" value={intake.address} />
          {!intake.enabled ? (
            <p className="text-sm text-muted-foreground">
              Email intake isn&apos;t switched on for this installation yet (it needs the inbound email setup).
            </p>
          ) : null}
          {message ? (
            <p role="status" className="text-sm text-muted-foreground">
              {message}
            </p>
          ) : null}
          {canRotate ? (
            <div>
              <Button variant="outline" size="sm" onClick={rotate} disabled={pending}>
                {pending ? "Replacing…" : "Replace address"}
              </Button>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </section>
  );
}
