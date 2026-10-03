import { ChannelName } from "@/components/outreach/badges";
import { formatDateTime } from "@/lib/format";
import type { ContactPlan } from "@/lib/outreach";

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

/** A "contact top N" dry run: the counts, then who gets what and who is skipped, and why. */
export function ContactPlanView({ plan }: { plan: ContactPlan }) {
  const { counts, entries } = plan;
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Plan totals">
        <Count label="Texts" value={counts.sms} />
        <Count label="Emails" value={counts.email} />
        <Count label="Held for quiet hours" value={counts.scheduled} />
        <Count label="Skipped" value={counts.skipped} />
      </dl>
      {counts.scheduled ? <p className="text-sm text-muted-foreground">Held texts go out when quiet hours end in each candidate&apos;s time zone.</p> : null}
      {entries.length ? (
        <ul className="divide-y rounded-lg border" aria-label="Who gets what">
          {entries.map((entry) => (
            <li key={entry.match_id} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 px-3 py-2 text-sm">
              <span className="font-medium">{entry.candidate.full_name}</span>
              {entry.channel ? (
                <span className="text-right text-muted-foreground">
                  <ChannelName channel={entry.channel} />
                  {entry.send_after ? <span className="block text-xs">Held until {formatDateTime(entry.send_after)}</span> : null}
                </span>
              ) : (
                <span className="w-full text-muted-foreground sm:w-auto sm:max-w-[60%] sm:text-right">
                  <span className="font-medium text-foreground">Skipped: </span>
                  {entry.block_text ?? "Can't be contacted."}
                </span>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-lg border border-dashed p-4 text-center text-sm text-muted-foreground">No new or shortlisted matches to contact.</p>
      )}
    </div>
  );
}
