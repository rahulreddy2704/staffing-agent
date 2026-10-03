"use client";

import { ArrowUp, CircleAlert, Download, EyeOff, LoaderCircle, RotateCcw, RotateCw, Sparkles } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { ApiError, api } from "@/lib/api";
import { formatRelativeTime } from "@/lib/format";
import { downloadResume } from "@/lib/submissions";
import { tailoredDownloadUrl, type TailoredEdit, type TailoredResume as Tailored } from "@/lib/preparation";
import { cn } from "@/lib/utils";

const TEXTAREA =
  "w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

function Column({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5 rounded-md border p-3">
      <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</p>
      {children}
    </div>
  );
}

/**
 * The tailored resume beside the base one (BS4). Tailoring only rewords, reorders and
 * emphasizes; every change traces to the base resume, and a line that doesn't is left out
 * (listed under "Left out"). Recruiter edits go through the same check on the server.
 */
export function TailoredResume({
  tailored,
  hasResume,
  onChanged,
  onRetailor,
}: {
  tailored: Tailored | null;
  hasResume: boolean;
  onChanged: (next: Tailored) => void;
  onRetailor: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingSummary, setEditingSummary] = useState(false);
  const [summary, setSummary] = useState("");

  if (!hasResume) {
    return <p className="text-sm text-muted-foreground">No parsed resume on file, so there&apos;s nothing to tailor. Upload one on the consultant&apos;s profile.</p>;
  }
  if (tailored === null || tailored.status === "generating") {
    return (
      <p role="status" className="flex items-center gap-2 text-sm">
        <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
        Tailoring the resume to this requirement…
      </p>
    );
  }

  async function run(task: () => Promise<Tailored | void>) {
    setBusy(true);
    setError(null);
    try {
      const next = await task();
      if (next) onChanged(next);
      return true;
    } catch (err) {
      setError(message(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const path = `/tailored-resumes/${encodeURIComponent(tailored.id)}`;
  const edit = (body: TailoredEdit) => run(() => api<Tailored>(path, { method: "PATCH", body }));
  const draft = tailored.status === "draft";
  const { diff } = tailored;
  const hidden = new Set(tailored.content.hidden ?? []);

  if (tailored.status === "failed") {
    return (
      <div className="space-y-2">
        <p role="alert" className="text-sm text-destructive">
          {tailored.error ?? "Tailoring failed."}
        </p>
        <Button size="sm" variant="outline" onClick={() => run(onRetailor)} disabled={busy}>
          <RotateCw aria-hidden="true" />
          Tailor again
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="secondary">
          {tailored.mode === "ai" ? <Sparkles aria-hidden="true" /> : null}
          {tailored.mode === "ai" ? "Reworded by AI" : "Reordered only"}
        </Badge>
        {tailored.status === "approved" ? (
          <Badge>Approved{tailored.approved_by ? ` by ${tailored.approved_by.name}` : ""}</Badge>
        ) : (
          <Badge variant="outline">Draft</Badge>
        )}
        {diff.counts ? (
          <span className="text-muted-foreground">
            {diff.counts.reworded} reworded · {diff.counts.moved_up} moved up · {diff.counts.hidden} hidden
          </span>
        ) : null}
      </div>
      {tailored.warning ? (
        <p className="flex gap-2 text-sm text-muted-foreground">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {tailored.warning}
        </p>
      ) : null}
      {tailored.stale ? (
        <p className="rounded-md border border-dashed p-2 text-sm" role="note">
          The consultant has a newer resume than the one this was tailored from. Tailor again to use it.
        </p>
      ) : null}

      <section aria-label="Summary" className="space-y-2">
        <h4 className="text-sm font-medium">Summary {diff.summary?.changed ? <span className="text-xs font-normal text-muted-foreground">(rewritten)</span> : null}</h4>
        {editingSummary ? (
          <form
            className="space-y-2"
            onSubmit={async (event) => {
              event.preventDefault();
              if (await edit({ summary: summary.trim() || null })) setEditingSummary(false);
            }}
          >
            <Label htmlFor="tailored-summary" className="sr-only">
              Summary
            </Label>
            <textarea id="tailored-summary" value={summary} onChange={(event) => setSummary(event.target.value)} rows={4} maxLength={3000} className={TEXTAREA} />
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={busy}>
                Save summary
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setEditingSummary(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            <Column title="Base resume">
              <p className="text-sm">{diff.summary?.before.join(" ") || "No summary"}</p>
            </Column>
            <Column title="Tailored">
              <p className="text-sm">{diff.summary?.after.join(" ") || "No summary"}</p>
              {draft ? (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setSummary((diff.summary?.after ?? []).join(" "));
                    setEditingSummary(true);
                  }}
                >
                  Edit summary
                </Button>
              ) : null}
            </Column>
          </div>
        )}
      </section>

      {diff.skills ? (
        <section aria-label="Skills" className="space-y-1.5">
          <h4 className="text-sm font-medium">Skills, must-haves first</h4>
          <ul className="flex flex-wrap gap-1">
            {diff.skills.after.map((skill) => (
              <li key={skill}>
                <Badge variant="outline" className={cn("font-normal", diff.skills?.moved_up.includes(skill) && "border-emerald-600/40 text-emerald-800 dark:text-emerald-300")}>
                  {diff.skills?.moved_up.includes(skill) ? <ArrowUp aria-label="moved up" /> : null}
                  {skill}
                </Badge>
              </li>
            ))}
          </ul>
          {diff.skills.left_out.length ? <p className="text-xs text-muted-foreground">Left off the list: {diff.skills.left_out.join(", ")}</p> : null}
        </section>
      ) : null}

      {diff.bullets?.length ? (
        <section aria-label="Experience changes" className="space-y-2">
          <h4 className="text-sm font-medium">Experience</h4>
          <ul className="space-y-2">
            {diff.bullets
              .filter((bullet) => bullet.reworded || bullet.moved_up || bullet.hidden)
              .map((bullet) => (
                <li key={bullet.id} className={cn("space-y-1.5 rounded-md border p-2 text-sm", bullet.hidden && "opacity-60")}>
                  <p className="text-xs text-muted-foreground">
                    {bullet.where}
                    {bullet.moved_up ? " · moved up" : ""}
                    {bullet.hidden ? " · hidden" : ""}
                  </p>
                  {bullet.reworded ? (
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Column title="Base resume">
                        <p>{bullet.before}</p>
                      </Column>
                      <Column title="Tailored">
                        <p>{bullet.after}</p>
                      </Column>
                    </div>
                  ) : (
                    <p>{bullet.after}</p>
                  )}
                  {draft ? (
                    <div className="flex flex-wrap gap-2">
                      {bullet.reworded ? (
                        <Button size="sm" variant="ghost" onClick={() => edit({ bullets: [{ id: bullet.id, text: null }] })} disabled={busy}>
                          <RotateCcw aria-hidden="true" />
                          Use the original wording
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => edit({ hidden: bullet.hidden ? [...hidden].filter((id) => id !== bullet.id) : [...hidden, bullet.id] })}
                        disabled={busy}
                      >
                        <EyeOff aria-hidden="true" />
                        {bullet.hidden ? "Show it" : "Hide it"}
                      </Button>
                    </div>
                  ) : null}
                </li>
              ))}
          </ul>
        </section>
      ) : null}

      {tailored.blocked.length ? (
        <section aria-label="Left out" className="space-y-1.5 rounded-md bg-muted/40 p-3">
          <h4 className="text-sm font-medium">Left out because the base resume doesn&apos;t show it</h4>
          <ul className="space-y-1 text-sm">
            {tailored.blocked.map((line) => (
              <li key={`${line.where}-${line.text}`}>
                <q>{line.text}</q> <span className="text-muted-foreground">({line.reason})</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {draft ? (
          <Button size="sm" onClick={() => run(() => api<Tailored>(`${path}/approve`, { method: "POST" }))} disabled={busy}>
            Approve tailored resume
          </Button>
        ) : null}
        <Button size="sm" variant="outline" onClick={() => downloadResume(tailoredDownloadUrl(tailored.id, "docx"))}>
          <Download aria-hidden="true" />
          Word
        </Button>
        <Button size="sm" variant="outline" onClick={() => downloadResume(tailoredDownloadUrl(tailored.id, "pdf"))}>
          <Download aria-hidden="true" />
          PDF
        </Button>
        <Button size="sm" variant="ghost" onClick={() => run(onRetailor)} disabled={busy}>
          <RotateCw aria-hidden="true" />
          Tailor again
        </Button>
      </div>
      {tailored.approved_at ? <p className="text-xs text-muted-foreground">Approved {formatRelativeTime(tailored.approved_at)}. Approved resumes can&apos;t change; tailor again to edit.</p> : null}
    </div>
  );
}
