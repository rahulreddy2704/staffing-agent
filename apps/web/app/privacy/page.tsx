import type { Metadata } from "next";

import { LegalPage, SupportContact } from "@/components/legal/legal-page";
import { businessDetails } from "@/lib/business";
import { APP_NAME } from "@/lib/constants";

export const metadata: Metadata = { title: "Privacy Policy" };

/** Public (outside the proxy matcher). Describes what the app actually stores and sends. */
export default async function PrivacyPage() {
  const { supportEmail, businessName } = await businessDetails();
  const operator = businessName ?? `the operator of ${APP_NAME}`;
  const contact = <SupportContact email={supportEmail} />;
  return (
    <LegalPage title="Privacy Policy" updated="[date]">
      <p>
        {APP_NAME} is software that staffing agencies use to find, contact, screen and submit candidates. It is run by{" "}
        {operator}. This policy explains what personal data the service holds, why, who it is shared with, and how to
        ask about it.
      </p>

      <h2>Who is responsible</h2>
      <p>
        For agency users&apos; accounts, {operator} decides how that data is used. For candidate data, the staffing
        agency that uploaded it decides how it is used (the agency is the controller, or Data Fiduciary under India&apos;s
        Digital Personal Data Protection Act); {operator} processes it on the agency&apos;s instructions.
      </p>

      <h2>What we collect</h2>
      <ul>
        <li>
          <strong>Agency users:</strong> name, work email, a password hash (never the password itself), role, sign-in
          times, and a log of actions taken in the app.
        </li>
        <li>
          <strong>Candidates (uploaded by agencies):</strong> resumes and the text in them, contact details (email,
          phone, LinkedIn), location, skills, work history, work authorization, rates and availability, the
          agency&apos;s notes and statuses, text and email messages exchanged with the agency, pre-screen chat answers,
          match scores, and records of submissions to clients. Also the evidence of text-message consent (where it came
          from and when) and opt-outs.
        </li>
        <li>
          <strong>Technical:</strong> server logs (IP address, time, request path) kept for security and debugging.
        </li>
      </ul>

      <h2>Why we use it</h2>
      <ul>
        <li>To provide the service to the agency: search, matching, outreach, pre-screens and submittals.</li>
        <li>To keep accounts secure and prevent abuse (for example, limiting repeated sign-in attempts).</li>
        <li>To honor opt-outs: when someone replies STOP or unsubscribes, their address stays blocked.</li>
      </ul>
      <p>
        AI features suggest parsed resumes, match rankings, message drafts and summaries. They do not make hiring
        decisions; a person at the agency reviews and decides.
      </p>

      <h2>Who we share it with</h2>
      <p>We share personal data only with the service providers that run the features below:</p>
      <ul>
        <li>
          <strong>Anthropic</strong> (AI model): resume and job text, candidate profile details, message replies
          and pre-screen answers, to parse, rank, draft, classify and summarize.
        </li>
        <li>
          <strong>Voyage AI</strong> (embeddings): a candidate&apos;s title, summary, skills and recent roles, for
          matching. Never names or contact details.
        </li>
        <li>
          <strong>SendGrid</strong> (Twilio): to send invite and outreach email and to receive replies and job orders sent
          by email.
        </li>
        <li>
          <strong>Twilio</strong>: to send and receive text messages.
        </li>
        <li>
          <strong>Hosting and object storage providers</strong>: to run the servers and the database and to store
          uploaded files.
        </li>
        <li>
          <strong>An agency&apos;s own mail server</strong>, when a recruiter connects their mailbox to send submittals.
        </li>
      </ul>
      <p>We do not sell personal data or use it for advertising.</p>

      <h2>Cookies and tracking</h2>
      <p>
        The app sets one cookie: an httpOnly session cookie that keeps you signed in. There are no analytics,
        advertising or tracking cookies or scripts, and fonts are served from our own servers.
      </p>

      <h2>How long we keep it</h2>
      <p>
        [Retention period] Candidate data is kept as agreed with the agency that uploaded it and is deleted on request.
        Opt-out records are kept so that a STOP or unsubscribe keeps being honored. Agency user accounts are kept while
        the agency uses the service.
      </p>

      <h2>Your rights and requests</h2>
      <p>
        You can ask to see, correct, export or delete your personal data, or withdraw consent. If an agency holds your
        data as a candidate, you can ask that agency directly, or contact us at {contact} and we will pass your request to
        the agency and help it respond. Reply STOP to any text, or use the unsubscribe link in any email, to stop
        messages at once.
      </p>

      <h2>Grievance officer (India)</h2>
      <p>
        For complaints under India&apos;s Digital Personal Data Protection Act, contact our grievance officer: [name], at{" "}
        {contact}. We will acknowledge and respond within the time the law requires.
      </p>

      <h2>Security</h2>
      <p>
        Data is encrypted in transit, each agency&apos;s data is isolated from every other agency&apos;s, passwords are
        hashed, and stored credentials are encrypted.
      </p>

      <h2>Changes</h2>
      <p>We will post changes to this policy here and update the date above.</p>
    </LegalPage>
  );
}
