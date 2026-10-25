"use client";

import { CircleAlert, History, Inbox, Pencil, Play, Plug, Plus, Power, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { RelativeTime } from "@/components/relative-time";
import { RunsSheet } from "@/components/sources/runs-sheet";
import { SourceSheet } from "@/components/sources/source-sheet";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { catalogEntry, runSummary, scheduleLabel, type CatalogAdapter, type Source } from "@/lib/sources";

interface SourcesViewProps {
  initialSources: Source[];
  catalog: CatalogAdapter[];
  canManage: boolean;
}

interface Notice {
  sourceId: string;
  ok: boolean;
  message: string;
}

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

const REFRESH_DELAYS_MS = [2_000, 5_000, 10_000, 20_000];

export function SourcesView({ initialSources, catalog, canManage }: SourcesViewProps) {
  const router = useRouter();
  const [sources, setSources] = useState(initialSources);
  const [editing, setEditing] = useState<Source | "new" | null>(null);
  const [runsFor, setRunsFor] = useState<Source | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);

  async function reload() {
    const data = await api<{ items: Source[] }>("/sources");
    setSources(data.items);
    router.refresh(); // the recent postings list is server-rendered
    return data.items;
  }

  /** A queued run finishes on the worker; look again a few times until it's recorded. */
  function watchRun(source: Source) {
    const before = source.last_run_at;
    let attempt = 0;
    const tick = () => {
      window.setTimeout(async () => {
        const items = await reload().catch(() => null);
        const updated = items?.find((item) => item.id === source.id);
        if (updated && updated.last_run_at !== before) {
          setNotice({ sourceId: source.id, ok: updated.last_status === "succeeded", message: updated.last_run ? `Run finished: ${runSummary(updated.last_run)}.` : "Run finished." });
          return;
        }
        attempt += 1;
        if (attempt < REFRESH_DELAYS_MS.length) tick();
      }, REFRESH_DELAYS_MS[attempt]);
    };
    tick();
  }

  async function act(source: Source, action: () => Promise<Notice | null>) {
    setBusy(source.id);
    setNotice(null);
    try {
      const result = await action();
      if (result) setNotice(result);
    } catch (error) {
      setNotice({ sourceId: source.id, ok: false, message: message(error) });
    } finally {
      setBusy(null);
    }
  }

  const runNow = (source: Source) =>
    act(source, async () => {
      try {
        await api(`/sources/${encodeURIComponent(source.id)}/run`, { method: "POST" });
      } catch (error) {
        // It just ran (maybe on its schedule): show that run instead.
        if (error instanceof ApiError && error.status === 429) {
          await reload();
          return { sourceId: source.id, ok: true, message: error.message };
        }
        throw error;
      }
      watchRun(source);
      return { sourceId: source.id, ok: true, message: "Run queued. The results appear here when it finishes." };
    });

  const testConnection = (source: Source) =>
    act(source, async () => {
      const result = await api<{ ok: boolean; message: string }>(`/sources/${encodeURIComponent(source.id)}/test`, { method: "POST" });
      return { sourceId: source.id, ...result };
    });

  const toggle = (source: Source) =>
    act(source, async () => {
      await api(`/sources/${encodeURIComponent(source.id)}`, { method: "PATCH", body: { enabled: !source.enabled } });
      await reload();
      return null;
    });

  const remove = (source: Source) => {
    if (!window.confirm(`Delete the source "${source.name}"?`)) return;
    return act(source, async () => {
      await api(`/sources/${encodeURIComponent(source.id)}`, { method: "DELETE" });
      await reload();
      return null;
    });
  };

  return (
    <section aria-labelledby="sources-title" className="space-y-4">
      <div className="flex items-center justify-between gap-4">
        <h2 id="sources-title" className="text-lg font-semibold">
          Sources
        </h2>
        {canManage ? (
          <Button onClick={() => setEditing("new")}>
            <Plus aria-hidden="true" />
            Add source
          </Button>
        ) : null}
      </div>

      {sources.length === 0 ? (
        <EmptyState
          icon={Inbox}
          title="No sources yet"
          description={canManage ? "Add the vendor requirements inbox first, then the job boards you search." : "An admin can add the vendor inbox and job boards here."}
        />
      ) : (
        <ul className="space-y-4">
          {sources.map((source) => {
            const entry = catalogEntry(catalog, source);
            const failing = source.last_status === "failed";
            const pending = busy === source.id;
            return (
              <li key={source.id}>
                <Card aria-labelledby={`source-${source.id}`}>
                  <CardHeader>
                    <CardTitle>
                      <h3 id={`source-${source.id}`} className="flex flex-wrap items-center gap-2">
                        {source.name}
                        <Badge variant="outline">{entry?.label ?? source.adapter}</Badge>
                        {source.enabled ? null : <Badge variant="secondary">Off</Badge>}
                        {failing ? <Badge variant="destructive">Failing</Badge> : null}
                      </h3>
                    </CardTitle>
                    <CardDescription>
                      {scheduleLabel(source.schedule_minutes)} · {source.posting_count} {source.posting_count === 1 ? "posting" : "postings"} · Last run{" "}
                      {source.last_run_at ? <RelativeTime value={source.last_run_at} /> : "never"}
                      {source.last_run && !failing ? ` (${runSummary(source.last_run)})` : null}
                    </CardDescription>
                    <CardAction className="flex flex-wrap justify-end gap-2">
                      <Button size="sm" variant="outline" onClick={() => runNow(source)} disabled={pending}>
                        <Play aria-hidden="true" />
                        Run now
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setRunsFor(source)}>
                        <History aria-hidden="true" />
                        Runs
                      </Button>
                    </CardAction>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {failing ? (
                      <Alert variant="destructive">
                        <CircleAlert aria-hidden="true" />
                        <AlertTitle>The last run failed</AlertTitle>
                        <AlertDescription>
                          <p>{source.last_error}</p>
                          <p>
                            {source.consecutive_failures > 1 ? `${source.consecutive_failures} failures in a row. ` : null}
                            {source.enabled && source.next_run_at ? (
                              <>
                                Next try <RelativeTime value={source.next_run_at} />.
                              </>
                            ) : null}
                          </p>
                        </AlertDescription>
                      </Alert>
                    ) : null}
                    {notice?.sourceId === source.id ? (
                      <p role="status" className={notice.ok ? "text-sm text-muted-foreground" : "text-sm text-destructive"}>
                        {notice.message}
                      </p>
                    ) : null}
                    {canManage ? (
                      <div className="flex flex-wrap gap-2">
                        <Button size="sm" variant="outline" onClick={() => testConnection(source)} disabled={pending}>
                          <Plug aria-hidden="true" />
                          Test connection
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => setEditing(source)}>
                          <Pencil aria-hidden="true" />
                          Edit
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => toggle(source)} disabled={pending}>
                          <Power aria-hidden="true" />
                          {source.enabled ? "Turn off" : "Turn on"}
                        </Button>
                        {source.posting_count === 0 ? (
                          <Button size="sm" variant="destructive" onClick={() => remove(source)} disabled={pending}>
                            <Trash2 aria-hidden="true" />
                            Delete
                          </Button>
                        ) : null}
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              </li>
            );
          })}
        </ul>
      )}

      <SourceSheet
        catalog={catalog}
        sources={sources}
        source={editing}
        onClose={() => setEditing(null)}
        onSaved={async () => {
          setEditing(null);
          await reload();
        }}
      />
      <RunsSheet source={runsFor} onClose={() => setRunsFor(null)} />
    </section>
  );
}
