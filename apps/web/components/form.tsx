import { CircleAlert, LoaderCircle } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

interface TextFieldProps extends Omit<ComponentProps<typeof Input>, "id" | "name"> {
  id: string;
  name: string;
  label: string;
  description?: ReactNode;
  error?: string;
}

/** Labelled input with an optional hint and an inline error wired up via aria-describedby. */
export function TextField({ id, name, label, description, error, ...inputProps }: TextFieldProps) {
  const descriptionId = description ? `${id}-description` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [descriptionId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <Field data-invalid={error ? true : undefined}>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Input
        id={id}
        name={name}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        {...inputProps}
      />
      {description ? <FieldDescription id={descriptionId}>{description}</FieldDescription> : null}
      {error ? <FieldError id={errorId}>{error}</FieldError> : null}
    </Field>
  );
}

/** Form-level error, announced to screen readers (role="alert"). */
export function FormAlert({ message, children }: { message: string | null; children?: ReactNode }) {
  if (!message) return null;
  return (
    <Alert variant="destructive">
      <CircleAlert aria-hidden="true" />
      <AlertDescription>
        <p>{message}</p>
        {children}
      </AlertDescription>
    </Alert>
  );
}

interface SubmitButtonProps extends Omit<ComponentProps<typeof Button>, "type"> {
  pending: boolean;
  pendingLabel: string;
}

/** Submit button that disables itself and shows a spinner while the request is in flight. */
export function SubmitButton({ pending, pendingLabel, children, disabled, ...props }: SubmitButtonProps) {
  return (
    <Button type="submit" disabled={pending || disabled} aria-busy={pending || undefined} {...props}>
      {pending ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
      {pending ? pendingLabel : children}
    </Button>
  );
}

/** Moves focus to the first field (in `order`) that has an error, after React renders it. */
export function focusFirstError(
  form: HTMLFormElement,
  order: readonly string[],
  errors: Partial<Record<string, string>>,
): void {
  const name = order.find((field) => errors[field]);
  if (!name) return;
  window.requestAnimationFrame(() => {
    const element = form.elements.namedItem(name);
    if (element instanceof HTMLElement) element.focus();
  });
}
