/**
 * Fills an application form with a prepared consultant: only empty fields, only the details
 * the extension is sure about, and the resume attached. It never submits the form: nothing
 * here clicks, presses keys or dispatches a submit event (rule 15; tests check it).
 */

import { FIELD_LABELS, choice, classify, isResumeInput, prefersResume, valueFor, type FieldKind } from "../lib/fields";
import type { PreparedSubmission, ResumeData } from "../lib/types";

export interface FillReport {
  filled: string[];
  attached: string | null;
  /** Required fields still empty after filling: questions for the recruiter. */
  left: number;
}

type TextField = HTMLInputElement | HTMLTextAreaElement;

const TEXT_TYPES = new Set(["", "text", "email", "tel", "url", "number", "search"]);

function visible(element: HTMLElement): boolean {
  if (element.hidden || element.closest("[hidden], [aria-hidden='true']")) return false;
  const style = window.getComputedStyle(element);
  return style.display !== "none" && style.visibility !== "hidden";
}

function textOf(node: Element | null | undefined): string {
  return node?.textContent?.replace(/\s+/g, " ").trim() ?? "";
}

/** Everything that says what a field is: its labels, aria text, placeholder, name and id. */
export function describe(element: HTMLElement): string {
  const parts: string[] = [];
  const labelled = (element as HTMLInputElement).labels;
  if (labelled) for (const label of Array.from(labelled)) parts.push(textOf(label));
  const ids = element.getAttribute("aria-labelledby");
  if (ids) for (const id of ids.split(/\s+/)) parts.push(textOf(element.ownerDocument.getElementById(id)));
  parts.push(element.getAttribute("aria-label") ?? "", element.getAttribute("placeholder") ?? "");
  if (parts.every((part) => !part)) {
    // Forms that put the label next to the field without for= (a common React pattern).
    const container = element.closest("fieldset, .field, .form-group, li, div");
    parts.push(textOf(container?.querySelector("legend, label")));
  }
  parts.push((element as HTMLInputElement).name ?? "", element.id ?? "");
  return parts.filter(Boolean).join(" ");
}

/** Set a value the way typing would, so React/Vue controlled inputs notice it. */
function setValue(element: TextField | HTMLSelectElement, value: string): void {
  const prototype = Object.getPrototypeOf(element) as object;
  const setter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
  if (setter) setter.call(element, value);
  else element.value = value;
  for (const type of ["input", "change"]) element.dispatchEvent(new Event(type, { bubbles: true }));
  element.dispatchEvent(new FocusEvent("blur"));
}

function setChecked(radio: HTMLInputElement): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "checked")?.set;
  if (setter) setter.call(radio, true);
  else radio.checked = true;
  for (const type of ["input", "change"]) radio.dispatchEvent(new Event(type, { bubbles: true }));
}

function fillText(element: TextField, submission: PreparedSubmission): FieldKind | null {
  if (element.value.trim() !== "") return null; // never overwrite what's there
  const kind = classify({ text: describe(element), autocomplete: element.getAttribute("autocomplete") ?? undefined });
  if (!kind) return null;
  const numeric = element instanceof HTMLInputElement && element.type === "number";
  let value = valueFor(kind, submission, numeric);
  if (kind === "sponsorship" || kind === "work_auth") {
    // A free-text box for a yes/no question gets the visa itself, which says both.
    value = submission.candidate.work_authorization;
  }
  if (!value || (numeric && Number.isNaN(Number(value)))) return null;
  setValue(element, value);
  return kind;
}

function fillSelect(element: HTMLSelectElement, submission: PreparedSubmission): FieldKind | null {
  if (element.selectedIndex > 0 && element.value !== "") return null;
  const kind = classify({ text: describe(element), autocomplete: element.getAttribute("autocomplete") ?? undefined });
  if (!kind) return null;
  const options = Array.from(element.options);
  const index = choice(kind, submission, options.map((option) => option.text || option.value));
  const option = index === null ? undefined : options[index];
  if (!option || option.disabled || option.value === "") return null;
  setValue(element, option.value);
  return kind;
}

function fillRadios(group: HTMLInputElement[], submission: PreparedSubmission): FieldKind | null {
  if (group.some((radio) => radio.checked)) return null;
  const first = group[0]!;
  const question = textOf(first.closest("fieldset")?.querySelector("legend")) || textOf(first.closest("[role='radiogroup'], .field, li, div")?.querySelector("label, legend, p"));
  const kind = classify({ text: `${question} ${first.name}` });
  if (!kind) return null;
  const labels = group.map((radio) => textOf(radio.labels?.[0]) || radio.value);
  const index = choice(kind, submission, labels);
  const chosen = index === null ? undefined : group[index];
  if (!chosen) return null;
  setChecked(chosen);
  return kind;
}

function base64ToBytes(base64: string): Uint8Array<ArrayBuffer> {
  const binary = atob(base64);
  const bytes = new Uint8Array(new ArrayBuffer(binary.length));
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

/** Attach the resume to the form's resume input (one named resume/CV first). */
export function attachResume(root: ParentNode, resume: ResumeData): string | null {
  const inputs = Array.from(root.querySelectorAll<HTMLInputElement>("input[type='file']")).filter((input) => !input.disabled && isResumeInput(describe(input)));
  const target = inputs.find((input) => prefersResume(describe(input))) ?? inputs[0];
  if (!target || (target.files && target.files.length > 0)) return null;
  const file = new File([base64ToBytes(resume.base64)], resume.filename, { type: resume.contentType });
  const transfer = new DataTransfer();
  transfer.items.add(file);
  target.files = transfer.files;
  for (const type of ["input", "change"]) target.dispatchEvent(new Event(type, { bubbles: true }));
  return file.name;
}

function emptyRequired(root: ParentNode): number {
  const fields = Array.from(root.querySelectorAll<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>("input, textarea, select")).filter(
    (field) => (field.required || field.getAttribute("aria-required") === "true") && visible(field) && !field.disabled && field.type !== "hidden",
  );
  const radioGroups = new Set<string>();
  let left = 0;
  for (const field of fields) {
    if (field instanceof HTMLInputElement && field.type === "radio") {
      if (radioGroups.has(field.name)) continue;
      radioGroups.add(field.name);
      const group = Array.from(root.querySelectorAll<HTMLInputElement>(`input[type='radio'][name='${CSS.escape(field.name)}']`));
      if (!group.some((radio) => radio.checked)) left += 1;
    } else if (field instanceof HTMLInputElement && (field.type === "checkbox" ? !field.checked : field.type === "file" ? !field.files?.length : !field.value.trim())) {
      left += 1;
    } else if (!(field instanceof HTMLInputElement) && !field.value.trim()) {
      left += 1;
    }
  }
  return left;
}

/** Fill every field the extension is sure about. Returns what it did, for the panel. */
export function fillForm(root: ParentNode, submission: PreparedSubmission, resume: ResumeData | null): FillReport {
  const filled = new Set<FieldKind>();
  const record = (kind: FieldKind | null) => kind && filled.add(kind);
  const radios = new Map<string, HTMLInputElement[]>();
  for (const element of Array.from(root.querySelectorAll<HTMLElement>("input, textarea, select"))) {
    if (!visible(element) || (element as HTMLInputElement).disabled || (element as HTMLInputElement).readOnly) continue;
    if (element instanceof HTMLSelectElement) record(fillSelect(element, submission));
    else if (element instanceof HTMLTextAreaElement) record(fillText(element, submission));
    else if (element instanceof HTMLInputElement) {
      if (element.type === "radio" && element.name) radios.set(element.name, [...(radios.get(element.name) ?? []), element]);
      else if (TEXT_TYPES.has(element.type)) record(fillText(element, submission));
    }
  }
  for (const group of radios.values()) record(fillRadios(group, submission));
  const attached = resume ? attachResume(root, resume) : null;
  return { filled: Array.from(filled, (kind) => FIELD_LABELS[kind]), attached, left: emptyRequired(root) };
}

/** Is there an application form here worth offering to fill? */
export function hasApplicationForm(root: ParentNode): boolean {
  return root.querySelector("input[type='file'], input[type='email'], input[autocomplete='given-name'], input[name*='first' i]") !== null;
}
