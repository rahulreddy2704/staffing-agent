/** The vendor step before Apply on a requirement. Mirrors the API's VendorContactOut. */

export type VendorContactStatus = "not_contacted" | "emailed" | "replied" | "confirmed_open";

export interface VendorContactTemplate {
  subject: string;
  body: string;
}

export interface VendorContact {
  job_id: string;
  status: VendorContactStatus;
  vendor_name: string | null;
  vendor_email: string | null;
  template: VendorContactTemplate;
  sent_subject: string | null;
  sent_body: string | null;
  emailed_at: string | null;
  reply_note: string | null;
  replied_at: string | null;
  confirmed_at: string | null;
  apply_unlocked: boolean;
}

export const VENDOR_STEPS: ReadonlyArray<{ status: VendorContactStatus; label: string }> = [
  { status: "not_contacted", label: "Not contacted" },
  { status: "emailed", label: "Emailed" },
  { status: "replied", label: "Replied" },
  { status: "confirmed_open", label: "Confirmed open" },
];

/** Index of the step the record is on, so earlier steps can be shown as done. */
export function stepIndex(status: VendorContactStatus): number {
  return VENDOR_STEPS.findIndex((step) => step.status === status);
}
