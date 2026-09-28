import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { CandidateProfile, WorkHistoryEntry } from "@/lib/types";

const monthFormatter = new Intl.DateTimeFormat("en-US", { month: "short", year: "numeric", timeZone: "UTC" });

/** "2021-03" -> "Mar 2021"; "2019" stays "2019". */
function formatPartialDate(value: string | null): string | null {
  if (!value) return null;
  const [year, month] = value.split("-");
  if (!month) return year;
  return monthFormatter.format(new Date(Date.UTC(Number(year), Number(month) - 1, 1)));
}

function dateRange(job: WorkHistoryEntry): string | null {
  const start = formatPartialDate(job.start_date);
  const end = job.is_current ? "Present" : formatPartialDate(job.end_date);
  if (!start && !end) return null;
  return `${start ?? "?"} – ${end ?? "?"}`;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-3">
      <h3 className="text-sm font-medium">{title}</h3>
      {children}
    </div>
  );
}

/** Read-only sections from the current resume (edit them by uploading a newer resume). */
export function ExperienceCard({ profile }: { profile: CandidateProfile | null }) {
  const empty = !profile || (!profile.work_history.length && !profile.education.length && !profile.certifications.length);
  return (
    <section aria-labelledby="experience-title">
      <Card>
        <CardHeader>
          <CardTitle>
            <h2 id="experience-title">Experience and education</h2>
          </CardTitle>
          <CardDescription>From the current resume.</CardDescription>
        </CardHeader>
        <CardContent className="gap-6">
          {empty ? (
            <p className="text-sm text-muted-foreground">
              No parsed resume yet. Candidates imported from a CSV get this section when a resume is uploaded.
            </p>
          ) : null}
          {profile?.work_history.length ? (
            <Section title="Work history">
              <ol className="space-y-3">
                {profile.work_history.map((job, index) => (
                  <li key={`${job.company}-${job.title}-${index}`} className="border-l-2 pl-3">
                    <p className="text-sm font-medium">{job.title ?? "Untitled role"}</p>
                    <p className="text-sm text-muted-foreground">
                      {[job.company, job.location].filter(Boolean).join(" · ")}
                    </p>
                    {dateRange(job) ? <p className="text-xs text-muted-foreground">{dateRange(job)}</p> : null}
                  </li>
                ))}
              </ol>
            </Section>
          ) : null}
          {profile?.education.length ? (
            <Section title="Education">
              <ul className="space-y-2">
                {profile.education.map((entry, index) => (
                  <li key={`${entry.institution}-${index}`} className="text-sm">
                    <p className="font-medium">{entry.institution ?? "School not stated"}</p>
                    <p className="text-muted-foreground">
                      {[[entry.degree, entry.field_of_study].filter(Boolean).join(", "), entry.end_year].filter(Boolean).join(" · ")}
                    </p>
                  </li>
                ))}
              </ul>
            </Section>
          ) : null}
          {profile?.certifications.length ? (
            <Section title="Certifications and licenses">
              <ul className="space-y-1 text-sm">
                {profile.certifications.map((cert, index) => (
                  <li key={`${cert.name}-${index}`}>
                    <span className="font-medium">{cert.name}</span>
                    {cert.issuer || cert.year ? (
                      <span className="text-muted-foreground"> · {[cert.issuer, cert.year].filter(Boolean).join(", ")}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            </Section>
          ) : null}
        </CardContent>
      </Card>
    </section>
  );
}
