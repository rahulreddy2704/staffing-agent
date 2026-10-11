import { connection } from "next/server";

export interface BusinessDetails {
  supportEmail: string | null;
  businessName: string | null;
}

/**
 * The operator's contact details, from SUPPORT_EMAIL and BUSINESS_NAME. Server components only:
 * read when the page is served (connection() opts out of prerendering), so changing them needs
 * a restart, not a rebuild. Unset values are null and their lines are left out.
 */
export async function businessDetails(): Promise<BusinessDetails> {
  await connection();
  return {
    supportEmail: process.env.SUPPORT_EMAIL?.trim() || null,
    businessName: process.env.BUSINESS_NAME?.trim() || null,
  };
}
