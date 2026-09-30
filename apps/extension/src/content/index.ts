/**
 * On a supported job site: offer the recruiter's prepared submissions, fill the application
 * form with the chosen one, and record "I submitted it" once they've clicked the site's own
 * Submit button. The extension never submits (rule 15).
 */

import { ask } from "../lib/messages";
import type { PreparedSubmission } from "../lib/types";
import { fillForm, hasApplicationForm } from "./fill";
import { button, element, mountPanel, paragraph, type PanelElements } from "./panel";

const RECHECK_MS = 1500;
let panel: PanelElements | null = null;
let dismissed = false;

function label(item: PreparedSubmission): string {
  return `${item.candidate.full_name} — ${item.job.title ?? "Requirement"}${item.end_client ? ` (${item.end_client})` : ""}`;
}

function show(render: (body: HTMLElement) => void): void {
  if (dismissed) return;
  panel ??= mountPanel(() => {
    dismissed = true;
    panel = null;
  });
  panel.body.replaceChildren();
  render(panel.body);
}

function showError(message: string): void {
  show((body) => body.append(paragraph(message, "error")));
}

async function markApplied(item: PreparedSubmission, body: HTMLElement, done: HTMLButtonElement): Promise<void> {
  done.disabled = true;
  const result = await ask({ type: "applied", submissionId: item.id });
  if (result.ok) {
    done.replaceWith(paragraph("Marked applied in StaffPilot.", "ok"));
  } else {
    done.disabled = false;
    body.append(paragraph(result.error, "error"));
  }
}

async function fill(item: PreparedSubmission, body: HTMLElement): Promise<void> {
  let resume = null;
  if (item.resume) {
    const answer = await ask({ type: "resume", submissionId: item.id });
    if (!answer.ok) body.append(paragraph(`Resume not attached: ${answer.error}`, "error"));
    else resume = answer.data;
  }
  const report = fillForm(document, item, resume);
  body.replaceChildren();
  body.append(paragraph(`Filled for ${item.candidate.full_name}:`));
  const list = element("ul");
  for (const name of report.filled) list.append(element("li", {}, name));
  if (report.attached) list.append(element("li", {}, `Resume: ${report.attached}`));
  if (!list.childElementCount) list.append(element("li", {}, "Nothing: the fields were already filled or not recognized."));
  body.append(list);
  if (report.left) body.append(paragraph(`${report.left} required ${report.left === 1 ? "question is" : "questions are"} left for you.`, "muted"));
  body.append(paragraph("Review everything, then click the site's own Submit button.", "muted"));
  const done = button("I submitted it", () => void markApplied(item, body, done), true);
  body.append(done);
}

function offer(items: PreparedSubmission[]): void {
  show((body) => {
    if (!items.length) {
      body.append(paragraph("No prepared submissions. Apply a consultant in StaffPilot first.", "muted"));
      return;
    }
    const matching = items.filter((item) => item.matches_page);
    body.append(paragraph(matching.length ? "Prepared for this posting:" : "Choose a prepared submission:", "muted"));
    const select = element("select", { "aria-label": "Prepared submission" });
    for (const item of matching.length ? [...matching, ...items.filter((i) => !i.matches_page)] : items) {
      select.append(element("option", { value: item.id }, label(item)));
    }
    const fillButton = button(
      "Fill form",
      () => {
        const item = items.find((candidate) => candidate.id === select.value);
        if (!item) return;
        fillButton.disabled = true;
        void fill(item, body);
      },
      true,
    );
    body.append(select, fillButton);
  });
}

async function start(): Promise<void> {
  const context = await ask({ type: "context", url: location.href });
  if (!context.ok) {
    if (context.status === 401) show((body) => body.append(paragraph("Connect StaffPilot from the extension's toolbar button.", "muted")));
    else if (hasApplicationForm(document)) showError(context.error);
    return;
  }
  const items = context.data;
  if (hasApplicationForm(document) || items.some((item) => item.matches_page)) {
    offer(items);
    return;
  }
  // Single-page apply flows (Dice's wizard) render the form later: look again for a while.
  let tries = 0;
  const timer = window.setInterval(() => {
    tries += 1;
    if (hasApplicationForm(document)) {
      window.clearInterval(timer);
      offer(items);
    } else if (tries > 40) window.clearInterval(timer);
  }, RECHECK_MS);
}

void start();
