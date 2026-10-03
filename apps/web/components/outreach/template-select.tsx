"use client";

import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { templateValue, type Channel, type MessageTemplate } from "@/lib/outreach";

/**
 * A channel's templates. `value` null means the channel's default, which the API picks when
 * no id is sent; that also covers a list that hasn't loaded or failed to load.
 */
export function TemplateSelect({
  id,
  channel,
  templates,
  value,
  onChange,
  disabled,
}: {
  id: string;
  channel: Channel;
  templates: MessageTemplate[] | null;
  value: string | null;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const options = (templates ?? []).filter((template) => template.channel === channel);
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{channel === "sms" ? "Text template" : "Email template"}</Label>
      <NativeSelect id={id} className="w-full" value={value ?? templateValue(options)} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
        {options.length ? (
          options.map((template) => (
            <NativeSelectOption key={template.id ?? `built-in-${template.channel}`} value={template.id ?? ""}>
              {template.name}
              {template.is_default ? " (default)" : ""}
            </NativeSelectOption>
          ))
        ) : (
          <NativeSelectOption value="">Default template</NativeSelectOption>
        )}
      </NativeSelect>
    </div>
  );
}

/** The id to send for a chosen template, or undefined for the channel's default. */
export function chosenTemplate(value: string | null): string | undefined {
  return value || undefined;
}
