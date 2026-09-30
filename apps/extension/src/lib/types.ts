/** The StaffPilot API's shapes (apps/api/app/modules/extension/schemas.py). */

export interface Me {
  user: { id: string; name: string; email: string };
  agency: { id: string; name: string };
}

export interface FillCandidate {
  id: string;
  full_name: string;
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  city: string | null;
  state: string | null;
  country: string | null;
  linkedin_url: string | null;
  title: string | null;
  years_experience: string | null;
  work_authorization: string | null;
  requires_sponsorship: boolean | null;
  availability: string | null;
}

export interface PreparedSubmission {
  id: string;
  status: string;
  method: "email" | "portal" | "easy_apply" | "unknown";
  posting_url: string | null;
  matches_page: boolean;
  job: { id: string; title: string | null };
  end_client: string | null;
  candidate: FillCandidate;
  rate: { amount: string; unit: "hour" | "year" } | null;
  resume: { filename: string; content_type: string; kind: "tailored" | "base" } | null;
}

export interface AppliedResult {
  id: string;
  status: string;
  applied_at: string | null;
}

export interface ResumeData {
  filename: string;
  contentType: string;
  base64: string;
}

/** What the extension keeps in chrome.storage.local. */
export interface Connection {
  portalOrigin?: string;
  token?: string;
  user?: Me["user"];
  agencyName?: string;
}
