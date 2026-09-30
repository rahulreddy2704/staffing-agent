import type { AppliedResult, Me, PreparedSubmission, ResumeData } from "./types";

/** Requests the content script and popup send to the background service worker. */
export type Request =
  | { type: "me" }
  | { type: "context"; url: string }
  | { type: "resume"; submissionId: string }
  | { type: "applied"; submissionId: string }
  | { type: "connect"; portalOrigin: string; token: string }
  | { type: "disconnect" };

export type Reply<T> = { ok: true; data: T } | { ok: false; error: string; status?: number };

export interface ReplyData {
  me: Me;
  context: PreparedSubmission[];
  resume: ResumeData;
  applied: AppliedResult;
  connect: Me;
  disconnect: null;
}

/** Ask the background worker; always resolves (errors come back as { ok: false }). */
export async function ask<K extends Request["type"]>(request: Extract<Request, { type: K }>): Promise<Reply<ReplyData[K]>> {
  try {
    const reply = (await chrome.runtime.sendMessage(request)) as Reply<ReplyData[K]> | undefined;
    return reply ?? { ok: false, error: "The extension didn't answer. Reload the page." };
  } catch {
    return { ok: false, error: "The extension was updated. Reload the page." };
  }
}
