"use client";

import { useState, type KeyboardEvent } from "react";

import { CsvUploader } from "@/components/candidates/csv-uploader";
import { ResumeUploader } from "@/components/candidates/resume-uploader";
import { cn } from "@/lib/utils";

const TABS = [
  { id: "resumes", label: "Upload resumes" },
  { id: "csv", label: "Import a CSV" },
] as const;

type TabId = (typeof TABS)[number]["id"];

/** Two ways in: resume files, or a CSV export. Keyboard: arrow keys move between tabs. */
export function CandidateImporter() {
  const [tab, setTab] = useState<TabId>("resumes");

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const index = TABS.findIndex((t) => t.id === tab);
    const next = TABS[(index + (event.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
    setTab(next.id);
    document.getElementById(`import-tab-${next.id}`)?.focus();
  }

  return (
    <div className="space-y-5">
      <div role="tablist" aria-label="How to add candidates" className="inline-flex rounded-lg bg-muted p-1" onKeyDown={onKeyDown}>
        {TABS.map((item) => (
          <button
            key={item.id}
            id={`import-tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            aria-controls={`import-panel-${item.id}`}
            tabIndex={tab === item.id ? 0 : -1}
            onClick={() => setTab(item.id)}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              tab === item.id ? "bg-background shadow-xs" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {item.label}
          </button>
        ))}
      </div>
      {TABS.map((item) => (
        <div
          key={item.id}
          id={`import-panel-${item.id}`}
          role="tabpanel"
          aria-labelledby={`import-tab-${item.id}`}
          hidden={tab !== item.id}
        >
          {item.id === "resumes" ? <ResumeUploader /> : <CsvUploader />}
        </div>
      ))}
    </div>
  );
}
