"use client";

import { CircleAlert, ExternalLink, LoaderCircle, Mail, Pencil, RotateCw, Unlink } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { BackChevron } from "@/components/back-chevron";
import { SkillChips } from "@/components/candidates/badges";
import { DateTime } from "@/components/date-time";
import { MatchesPanel } from "@/components/matching/matches-panel";
import { RelativeTime } from "@/components/relative-time";
import { C2CBadge, SkillsReadBadge } from "@/components/requirements/requirement-badges";
import { RequirementEdit } from "@/components/requirements/requirement-edit";
import { ConfirmationSheet, type ConfirmTarget } from "@/components/requirements/confirmation-sheet";
import { VendorContactCard } from "@/components/requirements/vendor-contact-card";
import { ApplySheet, type ApplyCandidate } from "@/components/submissions/apply-sheet";
import { RequirementSubmissions } from "@/components/submissions/requirement-submissions";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { EMPLOYMENT_LABELS } from "@/lib/jobs";
import {
  APPLY_METHOD_LABELS,
  EVIDENCE_LABELS,
  requirementLocation,
  requirementRate,
  requirementTitle,
  taxTermsLabel,
  visaList,
  type RequirementDetail,
} from "@/lib/requirements";

const POLL_MS = 2000;
const NONE = <span className="text-muted-foreground">Not stated</span>;

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-3 sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-sm [overflow-wrap:anywhere] sm:col-span-2">{children}</dd>
    </div>
  );
}

function Terms({ item }: { item: RequirementDetail }) {
  const edited = new Set(item.edited_fields);
  const mark = (field: string) => (edited.has(field) ? <span className="ml-2 text-xs text-muted-foreground">(edited)</span> : null);
  const sure = item.c2c_confidence && !edited.has("c2c_allowed") ? `${Math.round(Number(item.c2c_confidence) * 100)}% sure` : null;
  return (
    <dl className="divide-y">
      <Row label="Corp-to-corp">
        <C2CBadge value={item.c2c_allowed} />
        {sure ? <span className="ml-2 text-xs text-muted-foreground">{sure}</span> : null}
        {mark("c2c_allowed")}
      </Row>
      <Row label="Tax terms">
        {taxTermsLabel(item.tax_terms) ?? NONE}
        {mark("tax_terms")}
      </Row>
      <Row label="Visas accepted">
        {item.work_auth_allowed.length ? `${visaList(item.work_auth_allowed)} only` : "Any (not restricted)"}
        {mark("work_auth_allowed")}
      </Row>
      <Row label="Visas refused">
        {item.work_auth_blocked.length ? visaList(item.work_auth_blocked) : "None"}
        {mark("work_auth_blocked")}
      </Row>
      <Row label="Third parties">
        {item.third_party_ok === false ? "No third party" : item.third_party_ok ? "Accepted" : NONE}
        {mark("third_party_ok")}
      </Row>
    </dl>
  );
}

function Evidence({ item }: { item: RequirementDetail }) {
  const evidence = item.classification.evidence ?? [];
  if (evidence.length === 0) return <p className="text-sm text-muted-foreground">The posting doesn&apos;t state its tax terms, visas or third-party rules.</p>;
  return (
    <ul className="space-y-2 text-sm" aria-label="Where the terms come from">
      {evidence.map((entry) => (
        <li key={`${entry.field}-${entry.text}`}>
          <span className="text-muted-foreground">{EVIDENCE_LABELS[entry.field] ?? entry.field}: </span>
          <q className="font-mono text-xs">{entry.text}</q>
        </li>
      ))}
    </ul>
  );
}

export function RequirementView({ initial, timeline }: { initial: RequirementDetail; timeline: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [item, setItem] = useState(initial);
  // The consultant being applied (from Bench matches, or ?apply=<id> from a hotlist).
  const [applying, setApplying] = useState<ApplyCandidate | null>(null);
  // The consultant whose confirmation checklist is open (mockup C).
  const [confirming, setConfirming] = useState<ConfirmTarget | null>(null);
  // Bumped after an application, so the matches and submissions reload.
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState(false);
  // Apply stays shut until the vendor confirms the role is open (the vendor step's own card).
  const [vendorUnlocked, setVendorUnlocked] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const parsing = item.parse_status === "queued";
  const path = `/requirements/${encodeURIComponent(item.id)}`;

  useEffect(() => {
    if (!parsing) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await api<RequirementDetail>(path);
        setItem(next);
        if (next.parse_status !== "queued") {
          // The parse queued the bench's matching run: show it.
          setVersion((value) => value + 1);
          router.refresh();
        }
      } catch {
        // Try again on the next tick.
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [parsing, path, router]);

  const applyId = searchParams.get("apply");
  useEffect(() => {
    if (!applyId || !item.is_open) return;
    let current = true;
    api<ApplyCandidate>(`/candidates/${encodeURIComponent(applyId)}`)
      .then((candidate) => current && setApplying({ id: candidate.id, full_name: candidate.full_name }))
      .catch(() => current && setError("That consultant couldn't be found."));
    return () => {
      current = false;
    };
  }, [applyId, item.is_open]);

  function closeApply() {
    setApplying(null);
    if (applyId) router.replace(pathname, { scroll: false });
  }

  async function act(label: string, run: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    try {
      await run();
      setItem(await api<RequirementDetail>(path));
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  const jobPath = `/jobs/${encodeURIComponent(item.id)}`;
  const rate = requirementRate(item);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 space-y-1">
          <p className="text-sm font-medium text-muted-foreground">
            {item.vendor?.company ?? "Unknown vendor"}
            {item.end_client ? ` · for ${item.end_client}` : ""}
          </p>
          <div className="flex min-w-0 items-start gap-2">
            <BackChevron />
            <h1 className="min-w-0 text-2xl font-semibold tracking-tight [overflow-wrap:anywhere]">{requirementTitle(item)}</h1>
          </div>
          <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            {item.is_open ? <Badge>Open</Badge> : <Badge variant="outline">{item.status === "active" ? "Expired" : "Closed"}</Badge>}
            <SkillsReadBadge status={item.parse_status} />
            <span>{requirementLocation(item)}</span>
            {rate ? <span>· {rate}</span> : null}
            <span>
              · Posted <RelativeTime value={item.posted_at ?? item.received_at} />
            </span>
            {item.expires_at ? <span>· Leaves the feed <DateTime value={item.expires_at} /></span> : null}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {item.also_posted_by.length ? (
            <Button variant="outline" onClick={() => act("ungroup", () => api(`${path}/ungroup`, { method: "POST" }))} disabled={busy !== null}>
              <Unlink aria-hidden="true" />
              Not the same role
            </Button>
          ) : null}
          {item.is_open ? (
            <Button variant="outline" onClick={() => act("close", () => api(jobPath, { method: "PATCH", body: { status: "closed" } }))} disabled={busy !== null}>
              Close
            </Button>
          ) : null}
        </div>
      </div>

      {error ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription>
            <p>{error}</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {parsing ? (
        <Alert>
          <LoaderCircle className="animate-spin" aria-hidden="true" />
          <AlertDescription>
            <p role="status">Reading the skills and rates… The terms below are already read.</p>
          </AlertDescription>
        </Alert>
      ) : null}
      {item.parse_status === "failed" ? (
        <Alert variant="destructive">
          <CircleAlert aria-hidden="true" />
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
            <p>{item.parse_error ?? "The skills and rates couldn't be read."} The terms below don&apos;t need the AI.</p>
            <Button size="sm" variant="outline" onClick={() => act("reparse", () => api(`${jobPath}/reparse`, { method: "POST" }))} disabled={busy !== null}>
              <RotateCw aria-hidden="true" />
              Read again
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>Terms</CardTitle>
              {!editing ? (
                <CardAction>
                  <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                    <Pencil aria-hidden="true" />
                    Correct
                  </Button>
                </CardAction>
              ) : null}
            </CardHeader>
            <CardContent className="space-y-4">
              {editing ? (
                <RequirementEdit
                  item={item}
                  onCancel={() => setEditing(false)}
                  onSaved={(next) => {
                    setItem(next);
                    setEditing(false);
                    router.refresh();
                  }}
                />
              ) : (
                <>
                  <Terms item={item} />
                  <div className="space-y-2 rounded-md bg-muted/40 p-3">
                    <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">From the posting</p>
                    <Evidence item={item} />
                  </div>
                </>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Bench matches</CardTitle>
            </CardHeader>
            <CardContent>
              <MatchesPanel
                jobId={item.id}
                jobStatus={item.status}
                mode="requirement"
                refreshKey={version}
                applyLocked={!vendorUnlocked}
                onApply={(match) => vendorUnlocked && setApplying({ id: match.candidate.id, full_name: match.candidate.full_name })}
                onConfirm={(match) => setConfirming({ id: match.candidate.id, full_name: match.candidate.full_name })}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Role</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="divide-y">
                <Row label="Must-have skills">{item.must_have_skills.length ? <SkillChips skills={item.must_have_skills} /> : NONE}</Row>
                <Row label="Nice to have">{item.nice_to_have_skills.length ? <SkillChips skills={item.nice_to_have_skills} /> : NONE}</Row>
                <Row label="Experience">{item.min_years_experience ? `${Number(item.min_years_experience)}+ years` : NONE}</Row>
                <Row label="Employment">
                  {[item.employment_type ? EMPLOYMENT_LABELS[item.employment_type] : null, item.duration_text].filter(Boolean).join(" · ") || NONE}
                </Row>
                <Row label="Rate">{rate ?? NONE}</Row>
                <Row label="Interview">{item.interview_process ?? NONE}</Row>
              </dl>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>The posting</CardTitle>
            </CardHeader>
            <CardContent>
              <pre className="max-h-[32rem] overflow-auto text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{item.description_raw}</pre>
            </CardContent>
          </Card>
        </div>
        <div className="space-y-6">
          <VendorContactCard jobId={item.id} onUnlockedChange={setVendorUnlocked} />
          <RequirementSubmissions
            jobId={item.id}
            canApply={item.is_open && vendorUnlocked}
            defaults={{ end_client: item.end_client, vendor_contact_email: item.vendor_contact_email }}
            refreshKey={version}
            onChanged={() => setVersion((value) => value + 1)}
          />
          <Card>
            <CardHeader>
              <CardTitle>How to apply</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="divide-y">
                <Row label="Method">{APPLY_METHOD_LABELS[item.apply_method ?? "unknown"]}</Row>
                <Row label="Contact">
                  {item.vendor_contact_email ? (
                    <a href={`mailto:${item.vendor_contact_email}`} className="inline-flex items-center gap-1 underline">
                      <Mail className="size-3.5" aria-hidden="true" />
                      {item.vendor_contact_name ? `${item.vendor_contact_name} · ` : ""}
                      {item.vendor_contact_email}
                    </a>
                  ) : (
                    NONE
                  )}
                </Row>
                <Row label="Link">
                  {item.posting_url ? (
                    <a href={item.posting_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 underline">
                      Open posting
                      <ExternalLink className="size-3.5" aria-hidden="true" />
                    </a>
                  ) : (
                    NONE
                  )}
                </Row>
                <Row label="Vendor">{item.vendor ? `${item.vendor.company}${item.vendor.domain ? ` (${item.vendor.domain})` : ""}` : NONE}</Row>
                <Row label="End client">{item.end_client ?? NONE}</Row>
                <Row label="Came in">
                  {item.origin ? (
                    <Link href="/settings/sources" className="underline">
                      {item.origin.name}
                    </Link>
                  ) : item.source === "paste" ? (
                    "Pasted by a recruiter"
                  ) : (
                    NONE
                  )}
                </Row>
              </dl>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Also posted by</CardTitle>
            </CardHeader>
            <CardContent>
              {item.also_posted_by.length === 0 ? (
                <p className="text-sm text-muted-foreground">No other vendor has posted this role.</p>
              ) : (
                <ul className="divide-y text-sm">
                  {item.also_posted_by.map((other) => (
                    <li key={other.id} className="flex items-center justify-between gap-2 py-2">
                      <Link href={`/requirements/${other.id}`} className="truncate underline">
                        {other.vendor?.company ?? other.vendor_contact_email ?? "Unknown vendor"}
                      </Link>
                      <span className="shrink-0 text-xs text-muted-foreground">
                        {[requirementRate(other), other.c2c_allowed === false ? "No C2C" : null].filter(Boolean).join(" · ")}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Activity</CardTitle>
            </CardHeader>
            <CardContent>{timeline}</CardContent>
          </Card>
        </div>
      </div>
      <ApplySheet
        jobId={item.id}
        candidate={applying}
        defaults={{ end_client: item.end_client, vendor_contact_email: item.vendor_contact_email }}
        onClose={closeApply}
        onChanged={() => setVersion((value) => value + 1)}
      />
      <ConfirmationSheet
        key={confirming?.id ?? "none"}
        jobId={item.id}
        target={confirming}
        onClose={() => setConfirming(null)}
      />
    </div>
  );
}
