import { Check, CircleAlert, ExternalLink, Sparkles, Star, X } from "lucide-react";
import Link from "next/link";

import { Coverage } from "@/components/matching/match-card";
import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatRelativeTime } from "@/lib/format";
import { jobFor, jobHref, type HotlistItem } from "@/lib/hotlists";
import { FLAG_LABELS, REJECTION_LABELS, scoreTone } from "@/lib/matching";
import { requirementLocation, requirementRate, taxTermsLabel } from "@/lib/requirements";
import { cn } from "@/lib/utils";

const TONE_CLASSES = {
  strong: "border-emerald-600/30 bg-emerald-600/10 text-emerald-800 dark:text-emerald-300",
  fair: "border-amber-600/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  weak: "border-border bg-muted text-muted-foreground",
};

interface Props {
  item: HotlistItem;
  consultantId: string;
  busy: boolean;
  onShortlist: () => void;
  onReset: () => void;
  onReject: () => void;
}

/** One job on a consultant's hotlist, with the recruiter's decision about it. */
export function HotlistItemCard({ item, consultantId, busy, onShortlist, onReset, onReject }: Props) {
  const { job } = item;
  const title = job.title ?? "Untitled job";
  const requirement = job.kind === "external_requirement";
  const forWhom = jobFor(job);
  const details = [
    forWhom ? `for ${forWhom}` : null,
    job.vendor ? `via ${job.vendor.company}` : null,
    requirementLocation(job),
    requirementRate(job),
    taxTermsLabel(job.tax_terms),
  ].filter(Boolean);
  const decision =
    item.status === "rejected" && item.rejection_reason
      ? `${REJECTION_LABELS[item.rejection_reason]}${item.rejection_note ? `: ${item.rejection_note}` : ""}`
      : null;

  return (
    <li className="rounded-xl border bg-card p-4" aria-label={`${title}, score ${item.score}`}>
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="flex items-start gap-3 sm:w-24 sm:flex-col sm:items-center">
          <div className={cn("flex size-14 flex-col items-center justify-center rounded-xl border", TONE_CLASSES[scoreTone(item.score)])}>
            <span className="text-xl leading-none font-semibold tabular-nums">{item.score}</span>
            <span className="text-[10px] uppercase">score</span>
          </div>
          <p className="text-xs text-muted-foreground">
            {item.rank ? `#${item.rank}` : "Off the list"}
            {item.scored_by === "ai" ? (
              <span className="ml-1 inline-flex items-center gap-0.5" title="Scored by AI">
                <Sparkles className="size-3" aria-hidden="true" />
                AI
              </span>
            ) : null}
          </p>
        </div>

        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Link prefetch={false} href={jobHref(job)} className="font-medium underline-offset-4 hover:underline">
              {title}
            </Link>
            {item.status !== "new" ? <Badge variant={item.status === "rejected" ? "destructive" : "secondary"}>{item.status === "rejected" ? "Not a fit" : "Shortlisted"}</Badge> : null}
            {item.flags.map((flag) => (
              <Badge key={flag} variant="outline" className="border-amber-600/40 font-normal text-amber-800 dark:text-amber-300">
                <CircleAlert aria-hidden="true" />
                {FLAG_LABELS[flag] ?? flag}
              </Badge>
            ))}
          </div>
          {details.length ? <p className="text-sm text-muted-foreground">{details.join(" · ")}</p> : null}
          <p className="text-xs text-muted-foreground">
            Posted <RelativeTime value={job.posted_at ?? job.received_at} />
            {" · "}on this list since <RelativeTime value={item.first_ranked_at} />
          </p>
          <p className="text-sm">{item.reasons.summary}</p>
          <Coverage items={item.skill_coverage} />
          {item.reasons.strengths.length || item.reasons.gaps.length ? (
            <div className="grid gap-2 text-sm sm:grid-cols-2">
              {item.reasons.strengths.length ? (
                <ul className="space-y-0.5" aria-label="Strengths">
                  {item.reasons.strengths.map((text) => (
                    <li key={text} className="flex gap-1.5">
                      <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-700 dark:text-emerald-400" aria-hidden="true" />
                      {text}
                    </li>
                  ))}
                </ul>
              ) : null}
              {item.reasons.gaps.length ? (
                <ul className="space-y-0.5" aria-label="Gaps">
                  {item.reasons.gaps.map((text) => (
                    <li key={text} className="flex gap-1.5 text-muted-foreground">
                      <X className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                      {text}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
          {decision || item.decided_by ? (
            <p className="text-xs text-muted-foreground">
              {decision}
              {item.decided_by && item.decided_at ? `${decision ? " · " : ""}${item.decided_by.name}, ${formatRelativeTime(item.decided_at)}` : null}
            </p>
          ) : null}
        </div>

        <div className="flex flex-wrap gap-2 sm:w-36 sm:flex-col">
          {item.status === "new" ? (
            <Button size="sm" variant="outline" onClick={onShortlist} disabled={busy}>
              <Star aria-hidden="true" />
              Shortlist
            </Button>
          ) : (
            <Button size="sm" variant="ghost" onClick={onReset} disabled={busy}>
              Move back to new
            </Button>
          )}
          {requirement && item.status !== "rejected" ? (
            <Button size="sm" asChild>
              <Link href={`/requirements/${job.id}?apply=${encodeURIComponent(consultantId)}`} aria-label={`Apply to ${title}`}>
                Apply
              </Link>
            </Button>
          ) : null}
          {job.posting_url ? (
            <Button size="sm" variant="ghost" asChild>
              <a href={job.posting_url} target="_blank" rel="noopener noreferrer">
                Posting
                <ExternalLink aria-hidden="true" />
              </a>
            </Button>
          ) : null}
          {item.status !== "rejected" ? (
            <Button size="sm" variant="ghost" onClick={onReject} disabled={busy}>
              Not a fit
            </Button>
          ) : null}
        </div>
      </div>
    </li>
  );
}
