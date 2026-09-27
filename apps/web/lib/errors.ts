import type { FieldError } from "@/lib/types";

export interface ParsedApiError {
  message: string;
  fieldErrors: FieldError[];
}

const VALUE_ERROR_PREFIX = /^Value error,\s*/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function defaultErrorMessage(status: number): string {
  if (status === 0) return "We couldn't reach StaffPilot. Check your connection and try again.";
  if (status === 401) return "Your session has expired. Please sign in again.";
  if (status === 403) return "You don't have permission to do that.";
  if (status === 404) return "We couldn't find what you were looking for.";
  if (status === 409) return "That conflicts with existing data.";
  if (status === 422) return "Please check the form and try again.";
  if (status === 429) return "Too many attempts. Please wait a moment and try again.";
  if (status >= 500) return "Something went wrong on our side. Please try again.";
  return `The request failed (${status}). Please try again.`;
}

/**
 * Turns an API error body into a user-facing message plus per-field errors.
 * - `{"detail": "message"}` uses the message as-is.
 * - A 422 `{"detail": [{loc, msg}]}` maps each item to `{field: loc[last], message: msg}`,
 *   stripping Pydantic's leading "Value error, ".
 * - Anything else falls back to a message for the status code.
 */
export function parseApiError(status: number, payload: unknown): ParsedApiError {
  const detail = isRecord(payload) ? payload.detail : undefined;

  if (typeof detail === "string" && detail.trim() !== "") {
    return { message: detail, fieldErrors: [] };
  }

  if (Array.isArray(detail)) {
    const fieldErrors: FieldError[] = [];
    for (const item of detail) {
      if (!isRecord(item)) continue;
      const loc = Array.isArray(item.loc) ? item.loc : [];
      const last: unknown = loc.length > 0 ? loc[loc.length - 1] : undefined;
      const field = typeof last === "string" || typeof last === "number" ? String(last) : "";
      const raw = typeof item.msg === "string" ? item.msg : "";
      const message = raw.replace(VALUE_ERROR_PREFIX, "").trim() || "This value is invalid.";
      fieldErrors.push({ field, message });
    }
    if (fieldErrors.length > 0) {
      const message =
        fieldErrors.length === 1 ? fieldErrors[0].message : "Please correct the highlighted fields.";
      return { message, fieldErrors };
    }
  }

  return { message: defaultErrorMessage(status), fieldErrors: [] };
}
