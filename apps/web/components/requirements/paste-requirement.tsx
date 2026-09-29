"use client";

import { ClipboardPaste } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { FormAlert, SubmitButton } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ApiError, api } from "@/lib/api";
import type { RequirementDetail } from "@/lib/requirements";

/** Paste one vendor requirement (an email body or a job-board posting). */
export function PasteRequirement() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = String(data.get("text") ?? "").trim();
    const url = String(data.get("posting_url") ?? "").trim();
    if (text.length < 30) {
      setError("Paste the whole requirement (at least a few lines).");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const created = await api<RequirementDetail>("/requirements/intake/paste", {
        method: "POST",
        body: { text, posting_url: url || null },
      });
      router.push(`/requirements/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save the requirement. Please try again.");
      setPending(false);
    }
  }

  return (
    <>
      <Button onClick={() => setOpen(true)}>
        <ClipboardPaste aria-hidden="true" />
        Paste a requirement
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent className="sm:max-w-lg">
          <form onSubmit={handleSubmit} noValidate className="flex min-h-0 flex-1 flex-col">
            <SheetHeader>
              <SheetTitle>Paste a vendor requirement</SheetTitle>
              <SheetDescription>
                We read the tax terms, visa rules, vendor and how to apply right away, then the AI reads the skills and rates.
              </SheetDescription>
            </SheetHeader>
            <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-4">
              <FormAlert message={error} />
              <Field>
                <FieldLabel htmlFor="req-text">Requirement</FieldLabel>
                <textarea
                  id="req-text"
                  name="text"
                  rows={16}
                  maxLength={60000}
                  placeholder="Paste the vendor's email (subject, body and signature) or the posting…"
                  className="w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="req-url">Posting link (optional)</FieldLabel>
                <Input id="req-url" name="posting_url" type="url" maxLength={2000} placeholder="https://" />
                <FieldDescription>Where to apply, if the posting is on a vendor portal or job board.</FieldDescription>
              </Field>
            </div>
            <SheetFooter>
              <SubmitButton pending={pending} pendingLabel="Saving…">
                Add requirement
              </SubmitButton>
            </SheetFooter>
          </form>
        </SheetContent>
      </Sheet>
    </>
  );
}
