import { ShieldCheck } from "lucide-react";

// The four guarantees the product makes. Each names the test that enforces it, so a claim on
// this page is a claim CI checks. Keep in step with docs/PROJECT_PLAN.md ("Four guarantees").
const TESTS = "https://github.com/rahulreddy2704/staffing-agent/blob/main/apps/api/tests";

export const GUARANTEES = [
  {
    title: "Visa and tax terms are hard filters",
    text: "A consultant never sees a role their work authorization or tax terms block.",
    test: `${TESTS}/modules/hotlists/test_bench_filters.py`,
    testName: "test_a_consultant_never_sees_a_role_their_visa_or_tax_terms_block",
  },
  {
    title: "One send per consultant per end client",
    text: "Checked across every vendor, at apply, at send and again just before an email goes out.",
    test: `${TESTS}/modules/submissions/test_apply.py`,
    testName: "test_the_same_end_client_through_another_vendor_is_blocked",
  },
  {
    title: "Nothing goes out without a person clicking send",
    text: "Preparing a submission sends nothing. Only a recruiter's click, or a submit on the site, moves it on.",
    test: `${TESTS}/modules/submissions/test_trust.py`,
    testName: "test_nothing_is_sent_until_someone_clicks_send",
  },
  {
    title: "Every send is on the record",
    text: "Each submission shows its source, verification result, duplicate check and who clicked send.",
    test: `${TESTS}/modules/submissions/test_trust.py`,
    testName: "test_the_trail_shows_source_verification_duplicate_check_and_who_sent_it",
  },
] as const;

export function Guarantees() {
  return (
    <section aria-labelledby="guarantees-heading" className="mt-8 space-y-3 text-sm">
      <h2 id="guarantees-heading" className="flex items-center gap-2 font-semibold">
        <ShieldCheck aria-hidden="true" className="size-4" />
        Four guarantees, each checked by a test
      </h2>
      <ol className="space-y-3">
        {GUARANTEES.map((guarantee) => (
          <li key={guarantee.title} className="rounded-md border bg-background p-3">
            <p className="font-medium">{guarantee.title}</p>
            <p className="text-muted-foreground">{guarantee.text}</p>
            <a
              href={guarantee.test}
              className="mt-1 inline-block break-all text-xs underline underline-offset-4"
            >
              Test: {guarantee.testName}
            </a>
          </li>
        ))}
      </ol>
    </section>
  );
}
