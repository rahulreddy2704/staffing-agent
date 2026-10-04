import type { Metadata } from "next";
import Link from "next/link";

import { LegalPage, SupportContact } from "@/components/legal/legal-page";
import { businessDetails } from "@/lib/business";
import { APP_NAME } from "@/lib/constants";

export const metadata: Metadata = { title: "Terms of Service" };

/** Public (outside the proxy matcher). */
export default async function TermsPage() {
  const { supportEmail, businessName } = await businessDetails();
  const operator = businessName ?? `the operator of ${APP_NAME}`;
  return (
    <LegalPage title="Terms of Service" updated="[date]">
      <p>
        These terms apply to the staffing agency (&quot;the agency&quot;) that creates a {APP_NAME} workspace and to
        everyone it invites. {APP_NAME} is provided by {operator}. By creating a workspace or signing in, the agency
        accepts these terms.
      </p>

      <h2>Accounts</h2>
      <p>
        The agency is responsible for who it invites, for keeping passwords private, and for everything done in its
        workspace. Owners and admins can deactivate users at any time.
      </p>

      <h2>Candidate data</h2>
      <ul>
        <li>
          The agency warrants it has the right to upload and use every resume and candidate record it puts into{" "}
          {APP_NAME}, and that it gave candidates any notice the law requires.
        </li>
        <li>
          The agency handles requests from candidates about their data, with the export, delete and anonymise tools in
          the app. See the <Link href="/privacy" className="font-medium underline underline-offset-4">Privacy Policy</Link>.
        </li>
      </ul>

      <h2>Messages and consent</h2>
      <ul>
        <li>
          The agency warrants it holds the prior express written consent the TCPA (and similar laws) requires before
          it texts anyone, and that consent it records in the app (including by CSV import) is true.
        </li>
        <li>
          The agency complies with CAN-SPAM and similar laws: a real postal address in emails, honest subject lines, and
          honoring unsubscribes. {APP_NAME} blocks opted-out addresses; the agency must not work around that.
        </li>
      </ul>

      <h2>AI features</h2>
      <p>
        AI features suggest rankings, drafts and summaries and can be wrong. The agency must not make hiring,
        rejection or other employment decisions based on them without review by a person, and remains responsible for
        complying with employment and anti-discrimination law.
      </p>

      <h2>Acceptable use</h2>
      <ul>
        <li>No unlawful, deceptive or harassing messages, and no spam.</li>
        <li>No uploading data you have no right to, and no attempts to reach another agency&apos;s data.</li>
        <li>No probing, overloading or reverse engineering the service, and no sharing accounts.</li>
      </ul>

      <h2>Pilot and changes</h2>
      <p>
        During the pilot, features may change or stop. We will tell agencies about material changes to these terms
        before they take effect.
      </p>

      <h2>No warranty</h2>
      <p>
        The service is provided &quot;as is&quot; and &quot;as available&quot;, without warranties of any kind,
        including fitness for a particular purpose or uninterrupted, error-free operation.
      </p>

      <h2>Limitation of liability</h2>
      <p>[Limitation of liability clause to be provided by counsel.]</p>

      <h2>Ending use</h2>
      <p>
        The agency can stop using the service at any time and ask for its data to be exported or deleted. We may suspend
        a workspace that breaks these terms.
      </p>

      <h2>Contact</h2>
      <p>
        Questions about these terms: <SupportContact email={supportEmail} />.
      </p>
    </LegalPage>
  );
}
