import { Check, CircleAlert, Ghost, Sparkles, Star, X } from "lucide-react";
import Link from "next/link";

import { ReplyLabelBadge } from "@/components/outreach/badges";
import { PrescreenResult } from "@/components/prescreen/prescreen-result";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatLocation, formatRate, formatYears, workAuthorizationLabel } from "@/lib/candidates";
import { formatDateTime, formatRelativeTime } from "@/lib/format";
import { FLAG_LABELS, MATCH_STATUS_LABELS, decisionLabel, scoreTone, type Match, type MatchesMode, type SkillCoverage } from "@/lib/matching";
import type { Prescreen } from "@/lib/prescreen";
import { cn } from "@/lib/utils";

const TONE_CLASSES = {
  strong: "border-emerald-600/30 bg-emerald-600/10 text-emerald-800 dark:text-emerald-300",
  fair: "border-amber-600/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  weak: "border-border bg-muted text-muted-foreground",
};

export function Coverage({ items }: { items: SkillCoverage[] }) {
  if (items.length === 0) return null;
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Skill coverage">
      {items.map((item) => (
        <li key={`${item.kind}-${item.skill}`}>
          <Badge
            variant="outline"
            className={cn(
              "font-normal",
              item.kind === "nice" && "border-dashed",
              item.found ? "border-emerald-600/40 text-emerald-800 dark:text-emerald-300" : "text-muted-foreground",
            )}
            title={item.found ? (item.evidence === "resume" ? "Found in the resume" : "In the skill list") : "Not found"}
          >
            {item.found ? <Check aria-label="has" /> : <X aria-label="missing" />}
            {item.skill}
            {item.kind === "nice" ? <span className="sr-only"> (nice to have)</span> : null}
          </Badge>
        </li>
      ))}
    </ul>
  );
}

interface Props {
  match: Match;
  /** The candidate's latest pre-screen for this job (C5). */
  prescreen?: Prescreen;
  busy: boolean;
  readOnly: boolean;
  /** "requirement": a bench consultant for a C2C requirement, applied instead of contacted. */
  mode?: MatchesMode;
  onShortlist: () => void;
  onReset: () => void;
  onReject: () => void;
  /** Contact now (a job) or Apply (a requirement). */
  onContact: () => void;
  /** Make a client submittal (C6); a job's matches only. */
  onSubmittal?: () => void;
  /** Open the consultant's confirmation checklist (a requirement's matches only). */
  onConfirm?: () => void;
  /** Apply stays shut until the vendor confirms the role is open (requirements only). */
  applyLocked?: boolean;
}

export function MatchCard({ match, prescreen, busy, readOnly, mode = "job", onShortlist, onReset, onReject, onContact, onSubmittal, onConfirm, applyLocked = false }: Props) {
  const { candidate } = match;
  const tone = scoreTone(match.score);
  const visa = mode === "requirement" && candidate.work_authorization ? workAuthorizationLabel(candidate.work_authorization) : null;
  const details = [candidate.title, formatLocation({ ...candidate, country: null }), visa, formatYears(candidate.years_experience), formatRate(candidate.rate_expectation, candidate.rate_unit)].filter(Boolean);
  // An applied consultant is followed up in Submissions; the match itself can't change.
  const actionable = !readOnly && match.status !== "applied";
  const decision = decisionLabel(match);
  const must = match.skill_coverage.filter((item) => item.kind === "must");
  const nice = match.skill_coverage.filter((item) => item.kind === "nice");

  return (
    <li className="rounded-xl border bg-card p-4" aria-label={`${candidate.full_name}, score ${match.score}`}>
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="flex items-start gap-3 sm:w-24 sm:flex-col sm:items-center">
          <div className={cn("flex size-14 flex-col items-center justify-center rounded-xl border", TONE_CLASSES[tone])}>
            <span className="text-xl leading-none font-semibold tabular-nums">{match.score}</span>
            <span className="text-[10px] uppercase">score</span>
          </div>
          <p className="text-xs text-muted-foreground">
            {match.rank ? `#${match.rank}` : "Not in the latest run"}
            {match.scored_by === "ai" ? (
              <span className="ml-1 inline-flex items-center gap-0.5" title="Scored by AI">
                <Sparkles className="size-3" aria-hidden="true" />
                AI
              </span>
            ) : null}
          </p>
        </div>

        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Link prefetch={false} href={`/candidates/${candidate.id}`} className="font-medium underline-offset-4 hover:underline">
              {candidate.full_name}
            </Link>
            {match.status !== "new" ? <Badge variant={match.status === "rejected" ? "destructive" : "secondary"}>{MATCH_STATUS_LABELS[match.status]}</Badge> : null}
            {match.response ? (
              <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                {match.responded_at ? <span title={formatDateTime(match.responded_at)}>Replied {formatRelativeTime(match.responded_at)}:</span> : "Replied:"}
                <ReplyLabelBadge label={match.response} />
              </span>
            ) : null}
            {match.ghosting_risk ? (
              <Badge variant="outline" className="border-amber-600/40 font-normal text-amber-800 dark:text-amber-300" title={match.ghosting_risk}>
                <Ghost aria-hidden="true" />
                May have gone quiet
              </Badge>
            ) : null}
            {match.flags.map((flag) => (
              <Badge key={flag} variant="outline" className="border-amber-600/40 font-normal text-amber-800 dark:text-amber-300">
                <CircleAlert aria-hidden="true" />
                {FLAG_LABELS[flag] ?? flag}
              </Badge>
            ))}
          </div>
          {details.length ? <p className="text-sm text-muted-foreground">{details.join(" · ")}</p> : null}
          <p className="text-sm">{match.reasons.summary}</p>
          <Coverage items={[...must, ...nice]} />
          {match.reasons.strengths.length || match.reasons.gaps.length ? (
            <div className="grid gap-2 text-sm sm:grid-cols-2">
              {match.reasons.strengths.length ? (
                <ul className="space-y-0.5" aria-label="Strengths">
                  {match.reasons.strengths.map((text) => (
                    <li key={text} className="flex gap-1.5">
                      <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700 dark:text-emerald-400" aria-hidden="true" />
                      {text}
                    </li>
                  ))}
                </ul>
              ) : null}
              {match.reasons.gaps.length ? (
                <ul className="space-y-0.5" aria-label="Gaps">
                  {match.reasons.gaps.map((text) => (
                    <li key={text} className="flex gap-1.5 text-muted-foreground">
                      <X className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                      {text}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
          {prescreen ? <PrescreenResult screen={prescreen} /> : null}
          {decision || match.decided_by ? (
            <p className="text-xs text-muted-foreground">
              {decision}
              {match.decided_by && match.decided_at ? `${decision ? " · " : ""}${match.decided_by.name}, ${formatRelativeTime(match.decided_at)}` : null}
            </p>
          ) : null}
        </div>

        {actionable ? (
          <div className="flex flex-wrap gap-2 sm:w-36 sm:flex-col">
            {match.status === "new" ? (
              <Button size="sm" variant="outline" onClick={onShortlist} disabled={busy}>
                <Star aria-hidden="true" />
                Shortlist
              </Button>
            ) : (
              <Button size="sm" variant="ghost" onClick={onReset} disabled={busy}>
                Move back to new
              </Button>
            )}
            {onConfirm ? (
              <Button size="sm" variant="outline" onClick={onConfirm} disabled={busy} aria-label={`Confirm ${candidate.full_name} is open to the role`}>
                Confirm
              </Button>
            ) : null}
            <Button
              size="sm"
              onClick={onContact}
              disabled={busy || applyLocked}
              title={applyLocked ? "Confirm with the vendor that the role is open first" : undefined}
              aria-label={mode === "requirement" ? `Apply ${candidate.full_name}` : undefined}
            >
              {mode === "requirement" ? "Apply" : "Contact now"}
            </Button>
            {onSubmittal ? (
              <Button size="sm" variant="outline" onClick={onSubmittal} disabled={busy} aria-label={`Make a submittal for ${candidate.full_name}`}>
                Submittal
              </Button>
            ) : null}
            {match.status !== "rejected" ? (
              <Button size="sm" variant="ghost" onClick={onReject} disabled={busy}>
                Not a fit
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}
