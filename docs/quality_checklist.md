# Application Quality Checklist

**Project:** StaffPilot
**Review date:** 2026-10-21
**Status:** In progress; not a release approval. This is a repository-level review, not legal advice
or a production browser audit.

Update 2026-12-12: Playwright 39/39 and Cypress Chrome 5/5 passed on 2026-10-26 (browser-test-results file). Items 10, 13, 14 remain partial; item 20 browser point is resolved; live providers, staging load and legal items remain open.

| No. | Item | Status | Finding / evidence |
|---:|---|---|---|
| 1 | Privacy policy | Fail | [Privacy page](../apps/web/app/privacy/page.tsx) still contains `[Retention period]`; confirm categories, purposes, processors and retention with the operator. |
| 2 | Terms | Fail | [Terms page](../apps/web/app/terms/page.tsx) contains `[date]` and a counsel placeholder for liability. |
| 3 | Cookies policy | Partial | Privacy page explains the essential httpOnly session cookie; no separate cookie policy. |
| 4 | Cookie consent | N/A, verify | Source scan found no tracking scripts; the privacy page says only the essential session cookie is used. Recheck before adding analytics or embeds. |
| 5 | Refund/cancellation policy | Fail | Billing checkout exists; no refund or subscription cancellation terms were found in the public pages. |
| 6 | Form consent | Partial | Review each signup, candidate, import and outbound-contact flow against the final privacy notice and applicable consent requirements. |
| 7 | Data minimization | Partial | Sensitive-field regression tests block SSN/DOB/passport/bank additions. No field-by-field purpose audit was completed. |
| 8 | Tracking | Pass, source scan | No analytics, advertising pixels or tracking scripts found in `apps/web`; verify deployed tags and infrastructure separately. |
| 9 | Third-party embeds | Partial | No browser embeds found in source scan; live payment, email, SMS, calendar and storage processors still need vendor/privacy review. |
| 10 | Accessibility | Not checked | New scheduling, reactivation and settings screens have semantic labels/status messages, but no full WCAG or assistive-technology audit ran. |
| 11 | Image alt text | Not checked | No asset-by-asset review was performed. |
| 12 | Colour contrast | Not checked | No measured contrast audit ran. |
| 13 | Keyboard forms | Partial | New forms use labels and native controls; full keyboard and screen-reader testing remains. |
| 14 | Button labels | Partial | New flows use descriptive action labels; whole-product review remains. |
| 15 | Reviews | Pass, source scan | No testimonial or rating claims were found in the reviewed pages. |
| 16 | Product claims | Not checked | No whole-site claims audit or external substantiation review ran. |
| 17 | Business details | Fail | Confirm configured legal business name, support contact and address before release; public legal pages depend on deployment settings. |
| 18 | Asset copyright | Not checked | Licenses and attribution were not verified for every asset. |
| 19 | India DPDP requirements | Not checked | Requires operator/legal review of notice, consent, rights, grievance handling and safeguards for the actual deployment. |
| 20 | Other risks | Open | C10 email/SMS reply attribution and focused route tests are incomplete. C12 usage checks can overshoot under concurrency and count rejected SMS. Live ATS/calendar/Stripe provider credentials, staging load test and browser end-to-end flows remain unverified. |

**Release decision:** Recheck after legal placeholders and business details are resolved, then run
the outstanding accessibility, browser, provider and staging checks.
