"use client";

import { Pencil } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { CandidateStatusBadge, SkillChips } from "@/components/candidates/badges";
import { ProfileForm } from "@/components/candidates/profile-form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  formatLocation,
  formatPhone,
  formatRate,
  formatYears,
  workAuthorizationLabel,
} from "@/lib/candidates";
import { formatDateTime } from "@/lib/format";
import type { Candidate } from "@/lib/types";

function Row({ label, edited, children }: { label: string; edited?: boolean; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-3 sm:gap-4">
      <dt className="text-sm text-muted-foreground">
        {label}
        {edited ? <span className="ml-1 text-xs">(edited)</span> : null}
      </dt>
      <dd className="text-sm [overflow-wrap:anywhere] sm:col-span-2">{children}</dd>
    </div>
  );
}

const DASH = <span className="text-muted-foreground">—</span>;

const CONSENT_SOURCES: Record<NonNullable<Candidate["sms_consent_source"]>, string> = {
  csv_import: "from a CSV import",
  manual: "set by a recruiter",
  inbound_text: "texted START",
  api: "set through the API",
};

/** The candidate's fields, with an edit mode. Saving refreshes the page's timeline too. */
export function ProfileCard({ initial }: { initial: Candidate }) {
  const router = useRouter();
  const [candidate, setCandidate] = useState(initial);
  const [editing, setEditing] = useState(false);
  const edited = new Set(candidate.edited_fields);

  return (
    <section aria-labelledby="profile-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="profile-title">Profile</h2>
          </CardTitle>
          {!editing ? (
            <CardAction>
              <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                <Pencil aria-hidden="true" />
                Edit
              </Button>
            </CardAction>
          ) : null}
        </CardHeader>
        <CardContent>
          {editing ? (
            <ProfileForm
              candidate={candidate}
              onCancel={() => setEditing(false)}
              onSaved={(saved) => {
                setCandidate(saved);
                setEditing(false);
                router.refresh();
              }}
            />
          ) : (
            <dl className="divide-y">
              <Row label="Status" edited={edited.has("status")}>
                <CandidateStatusBadge status={candidate.status} />
              </Row>
              <Row label="Emails" edited={edited.has("emails")}>
                {candidate.emails.length ? (
                  <ul>
                    {candidate.emails.map((email) => (
                      <li key={email}>
                        <a href={`mailto:${email}`} className="underline-offset-4 hover:underline">
                          {email}
                        </a>
                      </li>
                    ))}
                  </ul>
                ) : (
                  DASH
                )}
                {candidate.email_opt_out ? <Badge variant="destructive" className="mt-1">Opted out of email</Badge> : null}
              </Row>
              <Row label="Phone numbers" edited={edited.has("phones")}>
                {candidate.phones.length ? candidate.phones.map(formatPhone).join(", ") : DASH}
                <span className="block text-xs text-muted-foreground">
                  {candidate.sms_opt_in ? "Consented to text messages" : "No consent to text messages recorded"}
                  {candidate.sms_opt_in && candidate.sms_consent_source && candidate.sms_consent_at
                    ? ` (${CONSENT_SOURCES[candidate.sms_consent_source]}, ${formatDateTime(candidate.sms_consent_at)})`
                    : null}
                </span>
              </Row>
              <Row label="LinkedIn" edited={edited.has("linkedin_url")}>
                {candidate.linkedin_url ? (
                  <a
                    href={`https://www.${candidate.linkedin_url}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline-offset-4 hover:underline"
                  >
                    {candidate.linkedin_url}
                  </a>
                ) : (
                  DASH
                )}
              </Row>
              <Row label="Location" edited={["city", "state", "country"].some((f) => edited.has(f))}>
                {formatLocation(candidate) ?? DASH}
              </Row>
              <Row label="Work authorization" edited={edited.has("work_authorization")}>
                {workAuthorizationLabel(candidate.work_authorization) ?? <span className="text-muted-foreground">Not stated</span>}
              </Row>
              <Row label="Experience" edited={edited.has("years_experience")}>
                {formatYears(candidate.years_experience) ?? DASH}
              </Row>
              <Row label="Desired rate" edited={edited.has("rate_expectation")}>
                {formatRate(candidate.rate_expectation, candidate.rate_unit) ?? DASH}
              </Row>
              <Row label="Availability" edited={edited.has("availability")}>
                {candidate.availability ?? DASH}
              </Row>
              <Row label="Skills" edited={edited.has("skills")}>
                <SkillChips skills={candidate.skills} />
              </Row>
              <Row label="Summary" edited={edited.has("summary")}>
                {candidate.summary ? <p className="whitespace-pre-line">{candidate.summary}</p> : DASH}
              </Row>
              <Row label="Source" edited={edited.has("source_detail")}>
                {candidate.source === "csv_import" ? "CSV import" : "Resume upload"}
                {candidate.source_detail ? ` · ${candidate.source_detail}` : ""}
              </Row>
            </dl>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
