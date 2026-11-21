// Types mirroring the C0 API contract (base /api/v1, JSON, snake_case).
// Timestamps are ISO 8601 strings with a UTC offset.

export type Role = "owner" | "admin" | "recruiter" | "bench_sales";
export type InviteRole = "admin" | "recruiter" | "bench_sales";
export type InviteStatus = "pending" | "accepted" | "revoked" | "expired";
export type ActorType = "user" | "system" | "ai";

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  is_active: boolean;
  last_login_at: string | null;
  mfa_enabled: boolean;
  created_at: string;
}

export interface Agency {
  id: string;
  name: string;
  plan: string;
  /** The Bench Sales section (on unless an owner or admin turned it off). */
  bench_sales_enabled: boolean;
  /** Jobs, outreach, inbox, pre-screen and submittals (on unless an owner or admin turned it off). */
  recruitment_enabled: boolean;
  created_at: string;
}

/**
 * Returned by signup, login and invite accept. The session token itself travels only in
 * the httpOnly `sp_session` cookie the API sets, so page scripts never see it.
 */
export interface Session {
  expires_at: string;
  user: User;
  agency: Agency;
}

/** GET /auth/me */
export interface Me {
  user: User;
  agency: Agency;
}

export interface UserRef {
  id: string;
  name: string;
}

export interface Invite {
  id: string;
  email: string;
  role: InviteRole;
  status: InviteStatus;
  invited_by: UserRef | null;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

/**
 * POST /invites. The link is emailed to the invitee; `invite_url` is only filled in when
 * the server isn't really sending email (development), so it's shown for copying instead.
 */
export interface InviteCreated extends Invite {
  invite_url: string | null;
  resent: boolean;
}

/** POST /invites/preview */
export interface InvitePreview {
  email: string;
  role: InviteRole;
  agency_name: string;
  expires_at: string;
}

export interface Activity {
  id: string;
  actor_type: ActorType;
  actor: UserRef | null;
  entity_type: string;
  entity_id: string;
  action: string;
  metadata: Record<string, unknown>;
  occurred_at: string;
}

export interface ListResponse<T> {
  items: T[];
}

// Request bodies

export interface SignupRequest {
  agency_name: string;
  name: string;
  email: string;
  password: string;
  /** Required when the server is invite-only (SIGNUP_CODE). */
  signup_code?: string;
}

/** POST /users/{id}/password-reset: a one-time link for the admin to pass on (never emailed). */
export interface PasswordResetLink {
  reset_url: string;
  expires_at: string;
}

export interface PasswordResetPreview {
  email: string;
  agency_name: string;
  expires_at: string;
}

/** GET /system/status (owners and admins): what the server has set up, yes or no. */
export interface SystemStatus {
  ai_key: boolean;
  embeddings_key: boolean;
  email_backend_real: boolean;
  sms_backend_real: boolean;
  storage_s3: boolean;
  signup_code_set: boolean;
  virus_scan: boolean;
}

export interface ResumeScanner {
  enabled: boolean;
}

export interface LoginRequest {
  email: string;
  password: string;
  /** The 6-digit authenticator code, sent after the server asks for it. */
  otp?: string;
}

export interface InvitePreviewRequest {
  token: string;
}

export interface InviteAcceptRequest {
  token: string;
  name: string;
  password: string;
}

export interface InviteCreateRequest {
  email: string;
  role: InviteRole;
}

export interface UpdateMeRequest {
  name: string;
}

/** One entry from a 422 `detail` list, keyed by the last element of `loc`. */
export interface FieldError {
  field: string;
  message: string;
}

export * from "./types-pipeline";
