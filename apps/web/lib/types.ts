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

// Candidates (C1)

export type WorkAuthorization =
  | "us_citizen"
  | "green_card"
  | "gc_ead"
  | "h1b"
  | "h4_ead"
  | "l2_ead"
  | "opt_ead"
  | "cpt"
  | "tn"
  | "other";
export type CandidateStatus = "active" | "placed" | "inactive" | "do_not_use";
export type CandidateSource = "resume_upload" | "csv_import";
export type RateUnit = "hour" | "year";
export type ResumeStatus = "queued" | "parsed" | "failed" | "duplicate";
export type MatchReason = "email" | "phone" | "linkedin" | "name" | "uploaded_to_candidate";
export type ImportKind = "resumes" | "csv";
export type ImportStatus = "pending_mapping" | "queued" | "processing" | "completed" | "failed";

/** GET /candidates items. Decimals arrive as strings ("6.5"). */
export interface CandidateListItem {
  id: string;
  full_name: string;
  title: string | null;
  email: string | null;
  phone: string | null;
  city: string | null;
  state: string | null;
  country: string | null;
  work_authorization: WorkAuthorization | null;
  skills: string[];
  years_experience: string | null;
  status: CandidateStatus;
  source: CandidateSource;
  last_contacted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CandidateList {
  items: CandidateListItem[];
  total: number;
}

export interface Candidate extends CandidateListItem {
  emails: string[];
  phones: string[];
  linkedin_url: string | null;
  summary: string | null;
  rate_expectation: string | null;
  rate_unit: RateUnit | null;
  availability: string | null;
  source_detail: string | null;
  sms_opt_in: boolean;
  email_opt_out: boolean;
  /** Fields a recruiter edited; later parses and imports leave them alone. */
  edited_fields: string[];
}

export interface WorkHistoryEntry {
  title: string | null;
  company: string | null;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  is_current: boolean;
}

export interface EducationEntry {
  institution: string | null;
  degree: string | null;
  field_of_study: string | null;
  end_year: number | null;
}

export interface CertificationEntry {
  name: string;
  issuer: string | null;
  year: number | null;
}

/** Read-only sections from the candidate's current resume. */
export interface CandidateProfile {
  work_history: WorkHistoryEntry[];
  education: EducationEntry[];
  certifications: CertificationEntry[];
}

export interface Resume {
  id: string;
  candidate_id: string | null;
  import_id: string | null;
  version: number | null;
  filename: string;
  content_type: string;
  file_size: number;
  status: ResumeStatus;
  match_reason: MatchReason | null;
  error_message: string | null;
  attempts: number;
  can_retry: boolean;
  parsed_at: string | null;
  created_at: string;
}

export interface ResumeDetail extends Resume {
  raw_text: string | null;
  parsed: Record<string, unknown> | null;
}

/** GET /candidates/{id} */
export interface CandidateDetail extends Candidate {
  resumes: Resume[];
  profile: CandidateProfile | null;
}

export type CandidateUpdateRequest = Partial<
  Pick<
    Candidate,
    | "full_name"
    | "emails"
    | "phones"
    | "linkedin_url"
    | "title"
    | "summary"
    | "city"
    | "state"
    | "country"
    | "work_authorization"
    | "skills"
    | "years_experience"
    | "rate_expectation"
    | "rate_unit"
    | "availability"
    | "status"
    | "source_detail"
    | "sms_opt_in"
    | "email_opt_out"
  >
>;

export interface CandidateImport {
  id: string;
  kind: ImportKind;
  status: ImportStatus;
  filename: string | null;
  total: number;
  created: number;
  merged: number;
  skipped: number;
  failed: number;
  queued: number;
  duplicate: number;
  error_message: string | null;
  created_by: UserRef | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface CsvPreview {
  headers?: string[];
  sample_rows?: string[][];
  suggested_mapping?: Record<string, string | null>;
}

export interface CsvField {
  field: string;
  label: string;
  multiple: boolean;
}

/** GET /candidate-imports/{id} */
export interface CandidateImportDetail extends CandidateImport {
  resumes: Resume[];
  row_errors: { row: number; message: string }[];
  preview: CsvPreview;
  column_mapping: Record<string, string>;
  fields: CsvField[];
}

/** POST /candidate-imports/resumes */
export interface ResumeUploadResult {
  candidate_import: CandidateImport | null;
  resumes: Resume[];
  rejected: { filename: string; reason: string }[];
}
