/**
 * Which consultant detail an application form field asks for, and the value to type. Pure
 * functions over a field's describing text, so they're tested without a browser page.
 */

import type { FillCandidate, PreparedSubmission } from "./types";

export type FieldKind =
  | "first_name"
  | "last_name"
  | "full_name"
  | "email"
  | "phone"
  | "linkedin"
  | "city"
  | "state"
  | "location"
  | "title"
  | "years"
  | "sponsorship"
  | "work_auth"
  | "rate"
  | "availability";

export interface FieldDescriptor {
  /** The field's label, aria-label, placeholder, name and id, joined. */
  text: string;
  autocomplete?: string;
}

export const FIELD_LABELS: Record<FieldKind, string> = {
  first_name: "First name",
  last_name: "Last name",
  full_name: "Name",
  email: "Email",
  phone: "Phone",
  linkedin: "LinkedIn",
  city: "City",
  state: "State",
  location: "Location",
  title: "Current title",
  years: "Years of experience",
  sponsorship: "Sponsorship",
  work_auth: "Work authorization",
  rate: "Rate",
  availability: "Availability",
};

const AUTOCOMPLETE: Record<string, FieldKind> = {
  "given-name": "first_name",
  "family-name": "last_name",
  name: "full_name",
  email: "email",
  tel: "phone",
  "tel-national": "phone",
  "address-level2": "city",
  "address-level1": "state",
  "organization-title": "title",
};

// About someone else (a reference, a referrer, an employer): never the consultant's details.
const SOMEONE_ELSE = /company|employer|school|university|college|reference|referr|emergency|recruiter|manager|supervisor|cover letter/;

// First match wins, so the specific patterns come before the general ones.
const PATTERNS: [FieldKind, RegExp][] = [
  ["linkedin", /linked\s*in/],
  ["email", /e-?mail/],
  ["phone", /phone|mobile|\bcell\b|\btel\b|telephone/],
  ["first_name", /first[\s_-]*name|given[\s_-]*name|\bfname\b|forename/],
  ["last_name", /last[\s_-]*name|surname|family[\s_-]*name|\blname\b/],
  ["sponsorship", /sponsor/],
  ["work_auth", /authori[sz]ed to work|work authori[sz]ation|legally (authori[sz]ed|eligible|permitted)|visa status|work permit|eligib\w* to work/],
  ["years", /years?\s*(of)?\s*(professional\s*|relevant\s*|total\s*)?(experience|exp\b)|total experience|experience \(years\)/],
  ["rate", /\brate\b|salary|compensation|pay expectation/],
  ["availability", /availab|notice period|start date|when can you start|earliest start/],
  ["title", /current (job )?title|job title|current (position|role)|headline|present title/],
  ["full_name", /full[\s_-]*name|^\s*name\s*\*?\s*$|\byour name\b|legal name|candidate name/],
  ["city", /\bcity\b|\btown\b/],
  ["state", /\bstate\b|province|region/],
  ["location", /location|where are you (located|based)|current address|address/],
];

export function normalize(text: string): string {
  return text.toLowerCase().replace(/\s+/g, " ").trim();
}

/** The consultant detail a field asks for, or null when it's something else (or unclear). */
export function classify(field: FieldDescriptor): FieldKind | null {
  const auto = field.autocomplete ? AUTOCOMPLETE[field.autocomplete.toLowerCase().split(" ").pop() ?? ""] : undefined;
  if (auto) return auto;
  const text = normalize(field.text);
  if (!text || SOMEONE_ELSE.test(text)) return null;
  for (const [kind, pattern] of PATTERNS) {
    if (pattern.test(text)) return kind;
  }
  return null;
}

function rateText(submission: PreparedSubmission, numeric: boolean): string | null {
  if (!submission.rate) return null;
  const amount = Number(submission.rate.amount);
  if (numeric) return String(amount);
  return submission.rate.unit === "hour" ? `$${amount}/hr` : `$${amount.toLocaleString("en-US")}/yr`;
}

function yearsText(candidate: FillCandidate): string | null {
  if (candidate.years_experience === null) return null;
  return String(Math.floor(Number(candidate.years_experience)));
}

/**
 * The text to type into a free-text or number field. Yes/no questions (sponsorship, work
 * authorization) are answered with "Yes"/"No", which choice() maps onto a select or radios.
 */
export function valueFor(kind: FieldKind, submission: PreparedSubmission, numeric = false): string | null {
  const c = submission.candidate;
  switch (kind) {
    case "first_name":
      return c.first_name || null;
    case "last_name":
      return c.last_name || null;
    case "full_name":
      return c.full_name;
    case "email":
      return c.email;
    case "phone":
      return c.phone;
    case "linkedin":
      return c.linkedin_url;
    case "city":
      return c.city;
    case "state":
      return c.state;
    case "location":
      return [c.city, c.state].filter(Boolean).join(", ") || null;
    case "title":
      return c.title;
    case "years":
      return yearsText(c);
    case "sponsorship":
      return c.requires_sponsorship === null ? null : c.requires_sponsorship ? "Yes" : "No";
    case "work_auth":
      // Asked as a yes/no ("Are you authorized to work in the US?") or as the visa itself.
      return c.work_authorization;
    case "rate":
      return rateText(submission, numeric);
    case "availability":
      return c.availability;
  }
}

/**
 * The option to pick among a select's or a radio group's choices, or null. A yes/no question
 * about work authorization is "Yes" whenever the visa is known; sponsorship follows the API.
 */
export function choice(kind: FieldKind, submission: PreparedSubmission, options: string[]): number | null {
  const normalized = options.map(normalize);
  const yesNo = normalized.some((text) => /^yes\b/.test(text)) && normalized.some((text) => /^no\b/.test(text));
  let wanted: string | null = null;
  if (yesNo) {
    if (kind === "sponsorship") wanted = valueFor(kind, submission);
    else if (kind === "work_auth") wanted = submission.candidate.work_authorization ? "Yes" : null;
    if (!wanted) return null;
    const index = normalized.findIndex((text) => text.startsWith(wanted!.toLowerCase()));
    return index >= 0 ? index : null;
  }
  const value = valueFor(kind, submission);
  if (!value) return null;
  const target = normalize(value);
  const exact = normalized.findIndex((text) => text === target);
  if (exact >= 0) return exact;
  const partial = normalized.findIndex((text) => text.length > 1 && (text.includes(target) || target.includes(text)));
  return partial >= 0 ? partial : null;
}

/** A file input for the resume, not a cover letter or a photo. */
export function isResumeInput(text: string): boolean {
  const value = normalize(text);
  if (/cover|photo|picture|avatar|transcript/.test(value)) return false;
  return true;
}

export function prefersResume(text: string): boolean {
  return /resume|résumé|\bcv\b|curriculum/.test(normalize(text));
}
