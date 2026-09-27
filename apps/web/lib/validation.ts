// Client-side checks that mirror the API contract, so most mistakes are caught
// before a round trip. The API remains the source of truth (422 errors still render inline).

export const PASSWORD_MIN_LENGTH = 10;
export const PASSWORD_MAX_LENGTH = 128;
export const NAME_MAX_LENGTH = 200;
export const EMAIL_MAX_LENGTH = 320;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export type Validator = (value: string) => string | undefined;

export function validateEmail(value: string): string | undefined {
  if (value.length === 0) return "Enter an email address.";
  if (value.length > EMAIL_MAX_LENGTH || !EMAIL_PATTERN.test(value)) return "Enter a valid email address.";
  return undefined;
}

export function validatePassword(value: string): string | undefined {
  if (value.length === 0) return "Enter a password.";
  if (value.length < PASSWORD_MIN_LENGTH) return `Use at least ${PASSWORD_MIN_LENGTH} characters.`;
  if (value.length > PASSWORD_MAX_LENGTH) return `Use ${PASSWORD_MAX_LENGTH} characters or fewer.`;
  return undefined;
}

export function validatePersonName(value: string): string | undefined {
  if (value.length === 0) return "Enter your name.";
  if (value.length > NAME_MAX_LENGTH) return `Use ${NAME_MAX_LENGTH} characters or fewer.`;
  return undefined;
}

export function validateAgencyName(value: string): string | undefined {
  if (value.length === 0) return "Enter your agency's name.";
  if (value.length < 2) return "Use at least 2 characters.";
  if (value.length > NAME_MAX_LENGTH) return `Use ${NAME_MAX_LENGTH} characters or fewer.`;
  return undefined;
}

export function required(message: string): Validator {
  return (value) => (value.length === 0 ? message : undefined);
}

/** Runs validators per field and returns only the fields that failed. */
export function validateFields<F extends string>(
  values: Record<F, string>,
  validators: Record<F, Validator>,
): Partial<Record<F, string>> {
  const errors: Partial<Record<F, string>> = {};
  for (const field of Object.keys(validators) as F[]) {
    const message = validators[field](values[field]);
    if (message) errors[field] = message;
  }
  return errors;
}

export function hasErrors(errors: Partial<Record<string, string>>): boolean {
  return Object.values(errors).some(Boolean);
}
