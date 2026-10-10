"use client";

import { LoaderCircle } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { PlacementValues } from "@/lib/nudges";

interface PlacementPromptProps {
  /** Who is being placed; null keeps it closed. */
  name: string | null;
  busy: boolean;
  /** `null` places them without a start date (nothing is sent about the start then). */
  onSubmit: (placement: PlacementValues | null) => void;
  onClose: () => void;
}

/** Asked when a submission is moved to Placed: when they start, and the rates. */
export function PlacementPrompt({ name, busy, onSubmit, onClose }: PlacementPromptProps) {
  return (
    <Sheet open={name !== null} onOpenChange={(open) => (open ? null : onClose())}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-md">{name !== null ? <PromptForm name={name} busy={busy} onSubmit={onSubmit} /> : null}</SheetContent>
    </Sheet>
  );
}

function PromptForm({ name, busy, onSubmit }: { name: string; busy: boolean; onSubmit: (placement: PlacementValues | null) => void }) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [bill, setBill] = useState("");
  const [pay, setPay] = useState("");
  const [unit, setUnit] = useState<"hour" | "year">("hour");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const placement: PlacementValues = { start_date: start };
    if (end) placement.end_date = end;
    if (bill) placement.bill_rate = bill;
    if (pay) placement.pay_rate = pay;
    if (bill || pay) placement.rate_unit = unit;
    onSubmit(placement);
  }

  return (
    <form onSubmit={submit} className="flex min-h-full flex-col gap-4" aria-label="Placement details">
      <SheetHeader>
        <SheetTitle>{name} is placed</SheetTitle>
        <SheetDescription>
          When do they start? Your follow-up rules use the date to message them around the start (see Settings → Follow-ups). You can change it later.
        </SheetDescription>
      </SheetHeader>
      <div className="space-y-4 px-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="placement-start">Start date</Label>
            <Input id="placement-start" type="date" value={start} onChange={(event) => setStart(event.target.value)} required />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="placement-end">End date (optional)</Label>
            <Input id="placement-end" type="date" value={end} min={start || undefined} onChange={(event) => setEnd(event.target.value)} />
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="space-y-1.5">
            <Label htmlFor="placement-bill">Bill rate</Label>
            <Input id="placement-bill" type="number" inputMode="decimal" min="0" step="0.01" value={bill} onChange={(event) => setBill(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="placement-pay">Pay rate</Label>
            <Input id="placement-pay" type="number" inputMode="decimal" min="0" step="0.01" value={pay} onChange={(event) => setPay(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="placement-unit">Per</Label>
            <NativeSelect id="placement-unit" className="w-full" value={unit} onChange={(event) => setUnit(event.target.value as "hour" | "year")}>
              <NativeSelectOption value="hour">Hour</NativeSelectOption>
              <NativeSelectOption value="year">Year</NativeSelectOption>
            </NativeSelect>
          </div>
        </div>
      </div>
      <SheetFooter>
        <Button type="submit" disabled={busy || !start}>
          {busy ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
          {busy ? "Saving…" : "Mark as placed"}
        </Button>
        <Button type="button" variant="ghost" disabled={busy} onClick={() => onSubmit(null)}>
          Place without a start date
        </Button>
      </SheetFooter>
    </form>
  );
}
