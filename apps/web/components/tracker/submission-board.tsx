"use client";

import { Clock, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PlacementPrompt } from "@/components/nudges/placement-prompt";
import { RelativeTime } from "@/components/relative-time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { ApiError, api } from "@/lib/api";
import type { PlacementValues } from "@/lib/nudges";
import { SUBMISSION_STATUS_LABELS, submissionRate, type SubmissionStatus } from "@/lib/submissions";
import { BOARD_COLUMNS, MOVE_TO, type BoardItem } from "@/lib/tracker";

function Card({ item, busy, onMove, onFollowUp }: { item: BoardItem; busy: boolean; onMove: (to: SubmissionStatus) => void; onFollowUp: () => void }) {
  const title = item.job.title ?? "Untitled requirement";
  const details = [item.end_client ? `for ${item.end_client}` : null, item.vendor ? `via ${item.vendor.company}` : null, submissionRate(item)].filter(Boolean);
  return (
    <li className="space-y-2 rounded-lg border bg-card p-3 text-sm" aria-label={`${item.candidate.full_name}, ${title}`}>
      <div className="space-y-0.5">
        <Link href={`/candidates/${item.candidate.id}`} className="font-medium underline-offset-4 hover:underline">
          {item.candidate.full_name}
        </Link>
        <p>
          <Link href={`/requirements/${item.job.id}`} className="underline-offset-4 hover:underline">
            {title}
          </Link>
        </p>
        {details.length ? <p className="text-muted-foreground">{details.join(" · ")}</p> : null}
        {item.applied_at ? (
          <p className="text-xs text-muted-foreground">
            Sent <RelativeTime value={item.applied_at} />
            {item.applied_by ? ` by ${item.applied_by.name}` : ""}
            {item.followed_up_at ? (
              <>
                {" · followed up "}
                <RelativeTime value={item.followed_up_at} />
              </>
            ) : null}
          </p>
        ) : null}
      </div>
      {item.follow_up_due ? (
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline" className="border-amber-600/40 font-normal text-amber-800 dark:text-amber-300">
            <Clock aria-hidden="true" />
            No reply in 48 hours
          </Badge>
          <Button size="sm" variant="outline" onClick={onFollowUp} disabled={busy} aria-label={`Followed up on ${item.candidate.full_name}`}>
            Followed up
          </Button>
        </div>
      ) : null}
      {item.status === "ready" ? (
        <Link href={`/requirements/${item.job.id}`} className="text-xs underline underline-offset-4">
          Finish applying on the requirement
        </Link>
      ) : (
        <NativeSelect
          aria-label={`Move ${item.candidate.full_name} to`}
          value=""
          disabled={busy}
          onChange={(event) => {
            if (event.target.value) onMove(event.target.value as SubmissionStatus);
          }}
        >
          <NativeSelectOption value="">Move to…</NativeSelectOption>
          {MOVE_TO.filter((status) => status !== item.status).map((status) => (
            <NativeSelectOption key={status} value={status}>
              {SUBMISSION_STATUS_LABELS[status]}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      )}
    </li>
  );
}

/** Every submission by stage: ready -> applied -> vendor replied -> interview -> placed / rejected. */
export function SubmissionBoard({ items, counts }: { items: BoardItem[]; counts: Record<SubmissionStatus, number> }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [placing, setPlacing] = useState<BoardItem | null>(null);

  async function act(task: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await task();
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const move = (item: BoardItem, to: SubmissionStatus, placement?: PlacementValues | null) => {
    // Placed asks for the start date first (the start-day follow-ups count from it).
    if (to === "placed" && placement === undefined) return setPlacing(item);
    setPlacing(null);
    return act(() => api(`/submissions/${encodeURIComponent(item.id)}/status`, { method: "POST", body: { status: to, ...(placement ? { placement } : {}) } }));
  };
  const followUp = (item: BoardItem) => act(() => api(`/submissions/${encodeURIComponent(item.id)}/follow-up`, { method: "POST", body: {} }));

  return (
    <div className="space-y-3">
      <PlacementPrompt name={placing?.candidate.full_name ?? null} busy={busy} onSubmit={(placement) => placing && move(placing, "placed", placement)} onClose={() => setPlacing(null)} />
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      {busy ? (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
          Saving…
        </p>
      ) : null}
      <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
        {BOARD_COLUMNS.map((column) => {
          const cards = items.filter((item) => item.status === column.status);
          return (
            <section key={column.status} aria-labelledby={`column-${column.status}`} className="min-w-0 space-y-2 rounded-xl bg-muted/40 p-2">
              <h2 id={`column-${column.status}`} className="flex items-center justify-between px-1 text-sm font-semibold">
                {column.label}
                <span className="text-xs font-normal text-muted-foreground tabular-nums">{counts[column.status] ?? 0}</span>
              </h2>
              {cards.length ? (
                <ul className="space-y-2" aria-label={column.label}>
                  {cards.map((item) => (
                    <Card key={item.id} item={item} busy={busy} onMove={(to) => move(item, to)} onFollowUp={() => followUp(item)} />
                  ))}
                </ul>
              ) : (
                <p className="px-1 py-4 text-center text-xs text-muted-foreground">None</p>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
