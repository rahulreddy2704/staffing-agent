import Link from "next/link";

import { ChannelIcon, ReplyLabelBadge } from "@/components/outreach/badges";
import { RelativeTime } from "@/components/relative-time";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CHANNEL_LABELS, formatAddress, jobRefTitle, threadHref, type Thread } from "@/lib/outreach";

/** The candidate's texts and emails with the agency, one conversation per number or address. */
export function CandidateConversations({ threads }: { threads: Thread[] }) {
  return (
    <section aria-labelledby="conversations-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="conversations-title">Conversations</h2>
          </CardTitle>
          <CardDescription>Texts and emails, with their replies.</CardDescription>
        </CardHeader>
        <CardContent>
          {threads.length ? (
            <ul className="divide-y">
              {threads.map((thread) => (
                <li key={thread.id}>
                  <Link href={threadHref(thread.id)} className="flex items-start gap-3 py-2 text-sm underline-offset-4 hover:underline">
                    <ChannelIcon channel={thread.channel} className="mt-0.5" />
                    <span className="min-w-0 flex-1">
                      <span className="block font-medium [overflow-wrap:anywhere]">
                        <span className="sr-only">{CHANNEL_LABELS[thread.channel]}: </span>
                        {formatAddress(thread.channel, thread.address)}
                      </span>
                      {thread.job ? <span className="block truncate text-xs text-muted-foreground">{jobRefTitle(thread.job)}</span> : null}
                    </span>
                    <span className="flex shrink-0 flex-col items-end gap-1">
                      {thread.last_label ? <ReplyLabelBadge label={thread.last_label} /> : null}
                      {thread.last_message_at ? <RelativeTime value={thread.last_message_at} className="text-xs text-muted-foreground" /> : null}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No texts or emails yet.</p>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
