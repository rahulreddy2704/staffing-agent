import { Bot, Sparkles } from "lucide-react";
import { unstable_rethrow } from "next/navigation";

import { RelativeTime } from "@/components/relative-time";
import { Skeleton } from "@/components/ui/skeleton";
import { activityActorName, activityLabel } from "@/lib/activity";
import { initials } from "@/lib/format";
import { serverApi } from "@/lib/server-api";
import type { Activity, ListResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

const AVATAR_CLASS = "flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold";

function ActorAvatar({ activity }: { activity: Activity }) {
  if (activity.actor_type === "system") {
    return (
      <span aria-hidden="true" className={cn(AVATAR_CLASS, "bg-muted text-muted-foreground")}>
        <Bot className="size-4" />
      </span>
    );
  }
  if (activity.actor_type === "ai") {
    return (
      <span aria-hidden="true" className={cn(AVATAR_CLASS, "bg-muted text-muted-foreground")}>
        <Sparkles className="size-4" />
      </span>
    );
  }
  return (
    <span aria-hidden="true" className={cn(AVATAR_CLASS, "bg-secondary text-secondary-foreground")}>
      {initials(activity.actor?.name ?? "")}
    </span>
  );
}

/** Server component: GET /activities?limit=N (newest first), streamed in behind a Suspense fallback. */
export async function RecentActivityList({ limit }: { limit: number }) {
  let items: Activity[];
  try {
    const data = await serverApi<ListResponse<Activity>>(`/activities?limit=${limit}`);
    items = Array.isArray(data?.items) ? data.items : [];
  } catch (error) {
    unstable_rethrow(error);
    console.error("[dashboard] Could not load recent activity", error);
    return (
      <p className="text-sm text-muted-foreground">
        We couldn&apos;t load recent activity. Refresh the page to try again.
      </p>
    );
  }

  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground">No activity yet. Actions your team takes will show up here.</p>;
  }
  return <ActivityItems items={items} />;
}

/** A list of activities, newest first: who did what, and when. */
export function ActivityItems({ items }: { items: Activity[] }) {
  const now = Date.now();
  return (
    <ol className="space-y-4">
      {items.map((activity) => (
        <li key={activity.id} className="flex items-start gap-3">
          <ActorAvatar activity={activity} />
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-2">
              <p className="truncate text-sm font-medium">{activityActorName(activity)}</p>
              <RelativeTime
                value={activity.occurred_at}
                now={now}
                className="shrink-0 text-xs text-muted-foreground"
              />
            </div>
            <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">{activityLabel(activity)}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function RecentActivitySkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      {[0, 1, 2].map((row) => (
        <div key={row} className="flex items-start gap-3">
          <Skeleton className="size-8 rounded-full" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-1/3" />
            <Skeleton className="h-4 w-4/5" />
          </div>
        </div>
      ))}
      <p role="status" className="sr-only">
        Loading recent activity…
      </p>
    </div>
  );
}
