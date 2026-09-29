import { Badge } from "@/components/ui/badge";
import { c2cLabel, taxTermsLabel, visaSummary, type Requirement } from "@/lib/requirements";
import type { JobParseStatus } from "@/lib/types";

/** C2C accepted, refused, or not stated. */
export function C2CBadge({ value }: { value: boolean | null }) {
  const variant = value === true ? "default" : value === false ? "destructive" : "outline";
  return <Badge variant={variant}>{c2cLabel(value)}</Badge>;
}

/** The AI reads skills and rates after intake; the terms never wait for it. */
export function SkillsReadBadge({ status }: { status: JobParseStatus | null }) {
  if (status === "queued") return <Badge variant="secondary">Reading…</Badge>;
  if (status === "failed") return <Badge variant="outline">Skills not read</Badge>;
  return null;
}

/** Tax terms, visa rules and third-party rule, as the posting states them. */
export function TermsBadges({ item }: { item: Requirement }) {
  // "C2C" alone repeats the C2C badge; "C2C / W2" adds to it.
  const terms = item.tax_terms.some((term) => term !== "c2c") ? taxTermsLabel(item.tax_terms) : null;
  const visas = visaSummary(item);
  return (
    <ul className="flex flex-wrap gap-1" aria-label="Terms">
      <li>
        <C2CBadge value={item.c2c_allowed} />
      </li>
      {terms ? (
        <li>
          <Badge variant="secondary">{terms}</Badge>
        </li>
      ) : null}
      {visas ? (
        <li>
          <Badge variant="outline">{visas}</Badge>
        </li>
      ) : null}
      {item.third_party_ok === false ? (
        <li>
          <Badge variant="outline">No third party</Badge>
        </li>
      ) : null}
    </ul>
  );
}
