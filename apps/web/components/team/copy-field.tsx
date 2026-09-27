"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

async function copyToClipboard(value: string, input: HTMLInputElement | null): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Permission denied or unfocused document: fall back to selecting the text.
    }
  }
  if (!input) return false;
  input.focus();
  input.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  }
}

interface CopyFieldProps {
  id: string;
  label: string;
  value: string;
}

/** Read-only input with a Copy button; works without the async Clipboard API (plain http). */
export function CopyField({ id, label, value }: CopyFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");
  const hintId = `${id}-hint`;

  useEffect(() => {
    if (status !== "copied") return;
    const timer = window.setTimeout(() => setStatus("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [status]);

  async function handleCopy() {
    setStatus((await copyToClipboard(value, inputRef.current)) ? "copied" : "failed");
  }

  return (
    <Field>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <div className="flex gap-2">
        <Input
          ref={inputRef}
          id={id}
          value={value}
          readOnly
          spellCheck={false}
          onFocus={(event) => event.currentTarget.select()}
          aria-describedby={status === "failed" ? hintId : undefined}
          className="font-mono text-xs md:text-xs"
        />
        <Button type="button" variant="outline" onClick={handleCopy} className="shrink-0">
          {status === "copied" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {status === "copied" ? "Copied" : "Copy link"}
        </Button>
      </div>
      {status === "failed" ? (
        <FieldDescription id={hintId}>
          Couldn&apos;t copy automatically. The link is selected, so press Ctrl+C (⌘C on Mac).
        </FieldDescription>
      ) : null}
      <span aria-live="polite" className="sr-only">
        {status === "copied" ? `${label} copied to clipboard` : ""}
      </span>
    </Field>
  );
}
