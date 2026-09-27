// Types mirroring the C0 API contract (base /api/v1, JSON, snake_case).
// Timestamps are ISO 8601 strings with a UTC offset.

export type Role = "owner" | "admin" | "recruiter";
export type InviteRole = "admin" | "recruiter";
export type InviteStatus = "pending" | "accepted" | "revoked" | "expired";
export type ActorType = "user" | "system" | "ai";

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface Agency {
  id: string;
  name: string;
  plan: string;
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
}

export interface LoginRequest {
  email: string;
  password: string;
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
