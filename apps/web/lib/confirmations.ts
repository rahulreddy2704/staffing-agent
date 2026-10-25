/** Consultant confirmation (mockup C). Mirrors the API's ConfirmationOut and PublicConfirmationOut. */

export type Answer = "yes" | "no" | "negotiating";
export type ItemKey = "location" | "work_type" | "pay_rate" | "availability";

export const ITEM_KEYS: readonly ItemKey[] = ["location", "work_type", "pay_rate", "availability"];

export const ANSWER_LABELS: Record<Answer, string> = {
  yes: "Yes",
  no: "No",
  negotiating: "Negotiating",
};

export interface ChecklistItem {
  key: ItemKey;
  label: string;
  answer: Answer | null;
}

export interface Confirmation {
  id: string;
  job_id: string;
  candidate_id: string;
  candidate_name: string;
  link_url: string;
  items: ChecklistItem[];
  notes: string | null;
  ready: boolean;
  sent_at: string | null;
  answered_at: string | null;
}

/** What the consultant sees on the link. Only the questions and the role title. */
export interface PublicConfirmation {
  agency_name: string;
  role_title: string;
  items: ChecklistItem[];
  answered: number;
  total: number;
}
