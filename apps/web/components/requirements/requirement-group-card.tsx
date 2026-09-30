import { Building2, Clock } from "lucide-react";
import Link from "next/link";

import { SkillChips } from "@/components/candidates/badges";
import { RelativeTime } from "@/components/relative-time";
import { SkillsReadBadge, TermsBadges } from "@/components/requirements/requirement-badges";
import { Badge } from "@/components/ui/badge";
import {
  APPLY_METHOD_LABELS,
  requirementLocation,
  requirementRate,
  requirementTitle,
  type RequirementGroup,
} from "@/lib/requirements";

/** One role: the newest posting stands for it, and every vendor that posted it is listed. */
export function RequirementGroupCard({ group }: { group: RequirementGroup }) {
  const [lead, ...others] = group.items;
  const rate = requirementRate(lead);
  const details = [requirementLocation(lead), rate, lead.duration_text].filter(Boolean).join(" · ");
  return (
    <article className="space-y-3 rounded-lg border p-4" aria-labelledby={`req-${lead.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          <h3 id={`req-${lead.id}`} className="font-medium">
            <Link href={`/requirements/${lead.id}`} className="outline-none hover:underline focus-visible:underline">
              {requirementTitle(lead)}
            </Link>
          </h3>
          <p className="text-sm text-muted-foreground">
            {details}
            {lead.end_client ? <> · for {lead.end_client}</> : null}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <SkillsReadBadge status={lead.parse_status} />
          {group.items.length > 1 ? <Badge variant="secondary">{group.items.length} vendors</Badge> : null}
        </div>
      </div>
      <TermsBadges item={lead} />
      {lead.must_have_skills.length ? <SkillChips skills={lead.must_have_skills} max={8} /> : null}
      <ul className="divide-y rounded-md border text-sm" aria-label="Posted by">
        {[lead, ...others].map((item) => (
          <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            <span className="flex min-w-0 items-center gap-2">
              <Building2 className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
              <Link href={`/requirements/${item.id}`} className="truncate hover:underline">
                {item.vendor?.company ?? item.vendor_contact_email ?? "Unknown vendor"}
              </Link>
            </span>
            <span className="flex items-center gap-3 text-xs text-muted-foreground">
              {item.origin ? <span>via {item.origin.name}</span> : null}
              {requirementRate(item) ? <span>{requirementRate(item)}</span> : null}
              <span>{APPLY_METHOD_LABELS[item.apply_method ?? "unknown"]}</span>
              <span className="flex items-center gap-1">
                <Clock className="size-3" aria-hidden="true" />
                <RelativeTime value={item.posted_at ?? item.received_at} />
              </span>
            </span>
          </li>
        ))}
      </ul>
    </article>
  );
}
