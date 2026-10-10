import { formatPhone } from "@/lib/candidates";
import type { Role } from "@/lib/types";

// --- API types (the outreach module; see apps/api/app/modules/outreach/schemas.py) ---------

export type Channel = "sms" | "email";
/** "auto" texts candidates who agreed to texts and emails the rest. */
export type ChannelMode = "auto" | Channel;
export type Direction = "outbound" | "inbound";
export type MessageKind = "outreach" | "reply" | "inbound";
export type MessageStatus = "scheduled" | "queued" | "sending" | "sent" | "delivered" | "failed" | "blocked" | "received";
export type BlockReason =
  | "opted_out"
  | "no_consent"
  | "no_address"
  | "invalid_address"
  | "do_not_use"
  | "limit_reached"
  | "no_sms_number"
  | "no_postal_address"
  | "already_contacted";
export type ReplyLabel = "interested" | "not_interested" | "question" | "wrong_number" | "opt_out" | "opt_in" | "other";
export type LabelSource = "keyword" | "ai" | "rules" | "recruiter";
/** How the signed-in recruiter's outreach email goes out. */
export type EmailSender = "mailbox" | "platform";

export interface PersonRef {
  id: string;
  full_name: string;
}

export interface JobRef {
  id: string;
  title: string | null;
}

/** Built-in templates have no id; they stand in when a channel has no default of its own. */
export interface MessageTemplate {
  id: string | null;
  name: string;
  channel: Channel;
  subject: string | null;
  body: string;
  is_default: boolean;
  built_in: boolean;
}

export interface TemplatePreview {
  subject: string | null;
  body: string;
  problems: string[];
}

export interface OutreachSettings {
  /** E.164, e.g. +15125550100. */
  sms_number: string | null;
  postal_address: string | null;
  quiet_start_hour: number;
  quiet_end_hour: number;
  daily_limit: number;
  weekly_limit: number;
  sms_backend: string;
  email_backend: string;
  sms_ready: boolean;
  email_ready: boolean;
  email_sender: EmailSender;
  email_from: string;
}

export type OutreachSettingsUpdate = Partial<
  Pick<OutreachSettings, "sms_number" | "postal_address" | "quiet_start_hour" | "quiet_end_hour" | "daily_limit" | "weekly_limit">
>;

export interface ContactRequest {
  channel: ChannelMode;
  top_n: number;
  sms_template_id?: string;
  email_template_id?: string;
  personalize: boolean;
  dry_run: boolean;
}

export interface PlanEntry {
  match_id: string;
  candidate: PersonRef;
  /** Null when the candidate is skipped (block_reason says why). */
  channel: Channel | null;
  block_reason: BlockReason | null;
  block_text: string | null;
  /** Set for a text held until quiet hours end. */
  send_after: string | null;
}

export interface PlanCounts {
  sms: number;
  email: number;
  scheduled: number;
  skipped: number;
}

/** POST /jobs/{id}/outreach: the plan (dry run) or what was queued. */
export interface ContactPlan {
  batch_id: string | null;
  counts: PlanCounts;
  entries: PlanEntry[];
}

export interface Draft {
  subject: string | null;
  body: string;
  personalized: boolean;
}

export interface OutreachMessage {
  id: string;
  thread_id: string;
  candidate_id: string | null;
  job_id: string | null;
  channel: Channel;
  direction: Direction;
  kind: MessageKind;
  status: MessageStatus;
  block_reason: BlockReason | null;
  subject: string | null;
  body: string;
  to_address: string;
  from_address: string | null;
  personalized: boolean;
  send_after: string | null;
  sent_at: string | null;
  delivered_at: string | null;
  error: string | null;
  label: ReplyLabel | null;
  label_source: LabelSource | null;
  label_confidence: number | null;
  label_reason: string | null;
  created_at: string;
  /** The follow-up rule that sent it, when it's an automatic nudge (C9). */
  nudge: string | null;
}

/** One conversation with one phone number or email address. */
export interface Thread {
  id: string;
  channel: Channel;
  /** E.164 phone number or lowercase email address. */
  address: string;
  /** Null for a number that wrote in and matches no candidate. */
  candidate: PersonRef | null;
  job: JobRef | null;
  last_message_at: string | null;
  unread_count: number;
  needs_reply: boolean;
  last_label: ReplyLabel | null;
  preview: string | null;
  last_direction: Direction | null;
}

export interface ThreadCounts {
  all: number;
  needs_reply: number;
  interested: number;
  unread: number;
}

export interface ThreadList {
  items: Thread[];
  total: number;
  counts: ThreadCounts;
}

export interface ThreadDetail {
  thread: Thread;
  messages: OutreachMessage[];
  jobs: JobRef[];
  opted_out: boolean;
  /** Why a reply can't be sent now, or null. */
  reply_block: string | null;
}

export interface JobOutreachRow {
  candidate: PersonRef;
  match_id: string | null;
  thread_id: string;
  channel: Channel;
  status: MessageStatus;
  block_reason: BlockReason | null;
  label: ReplyLabel | null;
  last_message_at: string;
  replies: number;
}

/** GET /unsubscribe/{token} (public). `address` is masked. */
export interface UnsubscribeStatus {
  agency_name: string;
  address: string;
  unsubscribed: boolean;
}

// --- Labels -----------------------------------------------------------------------------------

export const CHANNEL_LABELS: Record<Channel, string> = { sms: "Text", email: "Email" };

export const CHANNEL_MODES = [
  { id: "auto", label: "Auto", hint: "Text when they agreed to texts, otherwise email." },
  { id: "sms", label: "Text only", hint: "Only candidates who agreed to texts." },
  { id: "email", label: "Email only", hint: "Everyone with an email address who hasn't opted out." },
] as const satisfies readonly { id: ChannelMode; label: string; hint: string }[];

export const MESSAGE_STATUS_LABELS: Record<MessageStatus, string> = {
  scheduled: "Scheduled",
  queued: "Queued",
  sending: "Sending",
  sent: "Sent",
  delivered: "Delivered",
  failed: "Failed",
  blocked: "Blocked",
  received: "Received",
};

/** Short reasons for a blocked message (the full sentences are sending.BLOCK_TEXT). */
export const BLOCK_REASON_LABELS: Record<BlockReason, string> = {
  opted_out: "opted out",
  no_consent: "no consent to texts",
  no_address: "no address on file",
  invalid_address: "not a US number",
  do_not_use: "marked do not use",
  limit_reached: "message limit reached",
  no_sms_number: "no texting number",
  no_postal_address: "no postal address",
  already_contacted: "already contacted",
};

export const REPLY_LABELS: Record<ReplyLabel, string> = {
  interested: "Interested",
  not_interested: "Not interested",
  question: "Question",
  wrong_number: "Wrong number",
  opt_out: "Opted out",
  opt_in: "Opted in",
  other: "Other",
};

export const LABEL_SOURCE_LABELS: Record<LabelSource, string> = {
  keyword: "keyword",
  ai: "AI",
  rules: "rules",
  recruiter: "recruiter",
};

export const INBOX_VIEWS = [
  { id: "all", label: "All" },
  { id: "needs_reply", label: "Needs reply" },
  { id: "interested", label: "Interested" },
  { id: "unread", label: "Unread" },
  { id: "unknown", label: "Unknown sender" },
] as const;
export type InboxView = (typeof INBOX_VIEWS)[number]["id"];

/** rendering.VARIABLES, with what each one fills in. */
export const TEMPLATE_VARIABLES = [
  { name: "first_name", help: "The candidate's first name" },
  { name: "job_title", help: "The job's title" },
  { name: "rate", help: "The job's pay rate, like $70/hr" },
  { name: "location", help: "Where the job is, like Dallas, TX (hybrid)" },
  { name: "recruiter_name", help: "Your name" },
  { name: "agency_name", help: "Your agency's name" },
  { name: "personal_note", help: "Where the AI's one line about the candidate goes" },
] as const;

/** rendering.MAX_SMS_TEMPLATE and MAX_EMAIL_TEMPLATE. */
export const MAX_SMS_TEMPLATE = 480;
export const MAX_EMAIL_TEMPLATE = 5000;
/** ContactIn.top_n. */
export const MAX_CONTACT = 50;
export const DEFAULT_CONTACT = 20;
export const INBOX_PAGE_SIZE = 25;
/** How often the Inbox and the Outreach tab look for replies. */
export const REFRESH_MS = 10_000;

// --- Helpers ----------------------------------------------------------------------------------

export function canManageOutreach(role: Role): boolean {
  return role === "owner" || role === "admin";
}

/** "(512) 555-0142" for a US number, the email address as is. */
export function formatAddress(channel: Channel, address: string): string {
  return channel === "sms" ? formatPhone(address) : address;
}

/** The candidate's name, or the raw address for an unknown sender. */
export function threadTitle(thread: Pick<Thread, "candidate" | "channel" | "address">): string {
  return thread.candidate?.full_name ?? formatAddress(thread.channel, thread.address);
}

export function jobRefTitle(job: JobRef): string {
  return job.title ?? "Untitled job";
}

export function threadHref(threadId: string): string {
  return `/inbox?thread=${encodeURIComponent(threadId)}`;
}

const PERSONAL_NOTE = /\{\{\s*personal_note\s*\}\}/g;

/** A queued message keeps {{personal_note}} until the AI writes the note at send time. */
export function shownBody(body: string): string {
  return body.replace(PERSONAL_NOTE, "[AI note, added when it's sent]");
}

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** "2 texts and 1 email", or null when nothing goes out. */
export function sendableSummary(counts: PlanCounts): string | null {
  const parts = [counts.sms ? plural(counts.sms, "text", "texts") : null, counts.email ? plural(counts.email, "email", "emails") : null].filter(Boolean);
  return parts.length ? parts.join(" and ") : null;
}

/** The toast after "Send": "Queued 2 texts and 1 email. 1 held for quiet hours. 3 skipped." */
export function queuedSummary(counts: PlanCounts): string {
  const parts = [`Queued ${sendableSummary(counts) ?? "nothing"}.`];
  if (counts.scheduled) parts.push(`${counts.scheduled} held for quiet hours.`);
  if (counts.skipped) parts.push(`${counts.skipped} skipped.`);
  return parts.join(" ");
}

export function confidenceText(confidence: number | null): string | null {
  return confidence === null ? null : `${Math.round(confidence * 100)}%`;
}

/** "8 am", "12 pm", "9 pm". */
export function hourLabel(hour: number): string {
  const suffix = hour < 12 ? "am" : "pm";
  const twelve = hour % 12 === 0 ? 12 : hour % 12;
  return `${twelve} ${suffix}`;
}

// --- Inbox URL (/inbox?view=&channel=&page=&thread=) ----------------------------------------

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface InboxParams {
  view: InboxView;
  channel: Channel | null;
  page: number;
  thread: string | null;
}

export function parseInboxParams(get: (key: string) => string | null): InboxParams {
  const view = get("view");
  const channel = get("channel");
  const page = Number(get("page"));
  const thread = get("thread");
  return {
    view: INBOX_VIEWS.find((item) => item.id === view)?.id ?? "all",
    channel: channel === "sms" || channel === "email" ? channel : null,
    page: Number.isInteger(page) && page > 1 ? page : 1,
    thread: thread && UUID.test(thread) ? thread : null,
  };
}

export function inboxHref(params: InboxParams): string {
  const query = new URLSearchParams();
  if (params.view !== "all") query.set("view", params.view);
  if (params.channel) query.set("channel", params.channel);
  if (params.page > 1) query.set("page", String(params.page));
  if (params.thread) query.set("thread", params.thread);
  const text = query.toString();
  return text ? `/inbox?${text}` : "/inbox";
}

export function threadListPath(params: InboxParams): string {
  const query = new URLSearchParams({ view: params.view, limit: String(INBOX_PAGE_SIZE), offset: String((params.page - 1) * INBOX_PAGE_SIZE) });
  if (params.channel) query.set("channel", params.channel);
  return `/inbox/threads?${query}`;
}

/** The templates' select value: a template's id, or "" for the channel's default. */
export function templateValue(templates: readonly MessageTemplate[]): string {
  return templates.find((template) => template.is_default)?.id ?? "";
}
