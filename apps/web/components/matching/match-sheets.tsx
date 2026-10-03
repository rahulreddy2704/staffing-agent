"use client";

import { Mail, MessageSquare, Phone, Send } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { formatPhone } from "@/lib/candidates";
import { REJECTION_LABELS, type ContactChannel, type Match, type RejectionReason } from "@/lib/matching";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

interface SheetProps {
  match: Match | null;
  busy: boolean;
  error: string | null;
  onClose: () => void;
}

/** "Not a fit" with a reason. `question` names who or what is rejected; null closes it. */
export function RejectSheet({
  question,
  label = "Reject candidate",
  busy,
  error,
  onClose,
  onReject,
}: {
  question: string | null;
  /** The form's accessible name. */
  label?: string;
  busy: boolean;
  error: string | null;
  onClose: () => void;
  onReject: (reason: RejectionReason, note: string) => void;
}) {
  const [reason, setReason] = useState<RejectionReason | "">("");
  const [note, setNote] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (reason) onReject(reason, note.trim());
  }

  return (
    <Sheet
      open={question !== null}
      onOpenChange={(open) => {
        if (!open) {
          setReason("");
          setNote("");
          onClose();
        }
      }}
    >
      <SheetContent>
        <form onSubmit={submit} className="flex h-full flex-col" aria-label={label}>
          <SheetHeader>
            <SheetTitle>Not a fit</SheetTitle>
            <SheetDescription>
              {question} Reasons are kept to improve ranking later.
            </SheetDescription>
          </SheetHeader>
          <div className="space-y-4 px-4">
            <div className="space-y-2">
              <Label htmlFor="reject-reason">Reason</Label>
              <NativeSelect id="reject-reason" className="w-full" value={reason} onChange={(event) => setReason(event.target.value as RejectionReason)} required>
                <NativeSelectOption value="">Choose a reason</NativeSelectOption>
                {Object.entries(REJECTION_LABELS).map(([value, label]) => (
                  <NativeSelectOption key={value} value={value}>
                    {label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <div className="space-y-2">
              <Label htmlFor="reject-note">Note {reason === "other" ? "(required)" : "(optional)"}</Label>
              <textarea id="reject-note" value={note} onChange={(event) => setNote(event.target.value)} rows={3} maxLength={500} required={reason === "other"} className={TEXTAREA} />
            </div>
            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}
          </div>
          <SheetFooter>
            <Button type="submit" variant="destructive" disabled={busy || !reason}>
              Reject
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  );
}

/**
 * Contact now: send a text or email from StaffPilot (`onMessage` opens the message sheet), or
 * reach them another way and record it.
 */
export function ContactSheet({
  match,
  busy,
  error,
  onClose,
  onContacted,
  onMessage,
}: SheetProps & { onContacted: (channel: ContactChannel) => void; onMessage: () => void }) {
  const candidate = match?.candidate;
  const canEmail = Boolean(candidate?.email) && !candidate?.email_opt_out;
  const canText = Boolean(candidate?.phone) && Boolean(candidate?.sms_opt_in);
  return (
    <Sheet open={match !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle>Contact {candidate?.full_name}</SheetTitle>
          <SheetDescription>Send a text or email from StaffPilot, or reach them your usual way and record it here.</SheetDescription>
        </SheetHeader>
        {candidate ? (
          <div className="space-y-4 px-4">
            <Button className="w-full" disabled={busy} onClick={onMessage}>
              <Send aria-hidden="true" />
              Send a message
            </Button>
            <dl className="space-y-3 text-sm">
              <div>
                <dt className="text-muted-foreground">Phone</dt>
                <dd>
                  {candidate.phone ? (
                    <a className="font-medium underline-offset-4 hover:underline" href={`tel:${candidate.phone}`}>
                      {formatPhone(candidate.phone)}
                    </a>
                  ) : (
                    "No phone number on file"
                  )}
                  {candidate.phone && !candidate.sms_opt_in ? <p className="text-muted-foreground">No consent to text messages on file.</p> : null}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">Email</dt>
                <dd>
                  {candidate.email_opt_out ? (
                    <span>Opted out of email</span>
                  ) : candidate.email ? (
                    <a className="font-medium [overflow-wrap:anywhere] underline-offset-4 hover:underline" href={`mailto:${candidate.email}`}>
                      {candidate.email}
                    </a>
                  ) : (
                    "No email address on file"
                  )}
                </dd>
              </div>
            </dl>
            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}
            <div className="grid gap-2" role="group" aria-label="Record a contact made outside StaffPilot">
              <p className="text-sm font-medium">Contacted them another way?</p>
              <Button variant="outline" disabled={busy || !candidate.phone} onClick={() => onContacted("phone")}>
                <Phone aria-hidden="true" />
                I called them
              </Button>
              <Button variant="outline" disabled={busy || !canEmail} onClick={() => onContacted("email")}>
                <Mail aria-hidden="true" />
                I emailed them
              </Button>
              <Button variant="outline" disabled={busy || !canText} onClick={() => onContacted("sms")}>
                <MessageSquare aria-hidden="true" />
                I texted them
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => onContacted("other")}>
                Another way
              </Button>
            </div>
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
