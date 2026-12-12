# CLAUDE.md — StaffPilot

## Project
AI bench sales engine for US staffing agencies (the lead product): live C2C requirements pulled by
our API → matched to bench consultants → one view for the bench sales team → contact the vendor on a
proper match. Behind that: tailor resume → verify → apply → track submissions. Secondary module, off by default
(`recruitment_enabled`, ADR 017): recruitment job order → match → outreach → pre-screen → submittal
→ schedule → follow-up → analytics. Full plan: docs/PROJECT_PLAN.md

## Stack
- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Celery + Redis, Postgres 16 + pgvector. Dependencies via uv (apps/api/pyproject.toml + uv.lock).
- Frontend: Next.js 16 App Router, TypeScript, Tailwind, shadcn/ui
- AI: all LLM calls go through apps/api/app/ai/llm.py. Prompts live in app/ai/prompts/.
- How it fits together: docs/architecture.md. Why: docs/decisions/.

## Rules
1. Multi-tenant: every table has agency_id; every query uses the tenancy dependency. Never skip it.
   - Models subclass `TenantScoped` (app/core/tenancy.py). Routers take `tenant: Tenant` (or `TenantAdmin`) and use `tenant.db`. Tasks open `tenant_session(agency_id)`.
   - A migration that creates a tenant table calls `enable_tenant_rls("<table>")` (migrations/rls.py). A test fails if one is missing.
   - References between tenant tables use `same_agency_fk()` (composite `(agency_id, x_id)`, since FK checks ignore RLS); the target table needs `UNIQUE (agency_id, id)`.
   - There is no cross-tenant session. A lookup that must find the tenant first (login email, token links, later inbound webhooks) is a SECURITY DEFINER function created with `create_lookup_function()` in a migration and called via `cross_tenant_lookup()`. Return only what's needed to find the tenant, then switch to `tenant_session()`.
   - Add rows with `session.add()`. ORM `insert()`, bulk update by primary key and changing `agency_id` are refused.
2. Every create/update/send action calls log_activity() in the same transaction. Tests fail any commit that writes tenant rows without one (ActivityGuard in tests/support.py).
3. Module layout: router.py (HTTP only), service.py (logic), models.py, schemas.py, tasks.py.
4. No business logic in routers. No direct vendor calls outside integrations/ or ai/.
5. Slow work (parsing, embeddings, sending, LLM calls in bulk) runs in Celery tasks. Enqueue with `run_after_commit()` so workers only see committed rows.
6. LLM outputs must be validated against Pydantic schemas (`LLMClient.structured()` with a `StructuredOutput` subclass). Never invent candidate experience.
7. Never use protected attributes (name, age, gender, race, photo) in matching or scoring.
8. Respect opt-outs (sms_opt_in, email_opt_out) in every outreach path.
9. Write tests for every service function. Run `make test` before saying a task is done.
10. Create an Alembic migration for every model change. Review autogenerate output: it renders Enum CHECK constraints twice.
11. Keep secrets in .env; update .env.example when adding a variable.
12. Declare a `relationship()` for foreign keys between rows inserted in the same transaction. SQLAlchemy orders INSERTs by relationships, not by bare foreign keys.
13. Endpoints require a session by default. A public endpoint must be added to `PUBLIC_ENDPOINTS` in tests/test_app.py.
14. Bench module: tailored resumes may reword, reorder and emphasize only. Never add skills,
    employers, dates, certifications or projects. Every change must trace to the base resume.
15. Nothing submits on a third-party site without a human click. The extension never auto-submits.
16. Each external source is an adapter in modules/sources/adapters/ behind SourceAdapter.
17. Visa and tax terms are hard filters in matching; never rank a blocked consultant.
18. Block duplicate submissions per consultant + end client across all vendors.

## Commands
- make dev      # start all services
- make test     # run backend + frontend tests
- make e2e      # Playwright against the running stack
- make migrate  # apply migrations
- make seed     # load demo data (password: staffpilot-demo)
- Without Docker: see "Running without Docker" in README.md

## Current focus

Component: BS8 built (migration 0034, observe mode). Next: 14-day observe review before enforce (PROJECT_PLAN section 5.2), then BS8b.

Live status is in "Build Status.docx" (read at session start; update after every finished task).

# StaffPilot session rules

Session rules apply on top of the project rules above.

## Source of Truth
- Prioritize milestones in `docs/PROJECT_PLAN.md` before initiating script changes.
- Always cross-examine generated code layouts with the verification rules in the "Quality Checklist" section at the end of this file.
- Governance checks are the verdicts in `.claude/agents/05-scope-and-quality-guardian.md`.

## Execution Shortcuts
- **Test Backend & Frontend:** `make test`
- **Run Migrations:** `make migrate`
- **Seed Dev Data:** `make seed`
- **Re-verify Repomix Engine:** `repomix`

## Keep Documents Current
- After every finished task or commit: run `repomix` (regenerates the gitignored `repomix-output.xml`), and update `Build Status.docx`.
- Update `docs/architecture.md` and `docs/data-model.md` in the same change when a task changes structure, tables or endpoints.

## Communication
- **Conciseness (Caveman Mode):** Keep responses direct, dense, and terse. Omit greetings, transitional phrases, and pleasantries. Focus purely on technical code and actionable execution steps.

# Claude Code Advisory Pack — Strict Project Governance

Use this pack with any `docs/PROJECT_PLAN.md` to make Claude Code plan, build, review, and verify work with explicit quality gates. It contains five focused advisors designed to reduce bloat, prevent incorrect changes, preserve project intent, test adversarially, and deliver only verified work.

## Installation

The five advisors live in `.claude/agents/`:

```text
.claude/agents/
  01-plan-governor.md
  02-code-auditor.md
  03-correctness-adversary.md
  04-test-and-release-verifier.md
  05-scope-and-quality-guardian.md
```

Keep the project plan at the repository root as `docs/PROJECT_PLAN.md`. Then add the **Project Rules** section at the end of the root `CLAUDE.md` file, or create `CLAUDE.md` from the template below.

Subagents are Markdown files with YAML frontmatter. Project-scoped agents live in `.claude/agents/`; user-scoped agents can instead live in `~/.claude/agents/`. Claude Code also loads `CLAUDE.md` at session start. Keep persistent instructions concise, and use tests, builds, linters, and other executable checks as verification evidence rather than trusting a completion claim. [web:2][web:3]

---

# File: `CLAUDE.md`

```markdown
# Project Operating Rules

## Source of truth

- Read `docs/PROJECT_PLAN.md` before planning, changing code, or declaring work complete.
- Treat the plan's goals, non-goals, constraints, acceptance criteria, and verification commands as binding.
- If the plan is absent, ambiguous, contradictory, or stale, stop before implementation and ask targeted questions or propose a minimal plan update.
- Do not silently expand scope. Record required plan changes before implementing them.

## Mandatory workflow

1. Inspect the relevant code, tests, configuration, and existing project conventions.
2. For multi-file, risky, architectural, security-sensitive, data-migration, dependency, or public-API work: create or update a concrete plan before editing.
3. Use the `plan-governor` advisor before implementation when the task is not trivially scoped.
4. Implement the smallest correct change that satisfies the relevant acceptance criteria.
5. Use the `code-auditor` advisor after meaningful code changes.
6. Use the `correctness-adversary` advisor for changed behavior, concurrency, data handling, authorization, error handling, or boundary conditions.
7. Run the project’s narrowest relevant checks first, then all required verification commands in `docs/PROJECT_PLAN.md`.
8. Use the `test-and-release-verifier` advisor before claiming the task is complete.
9. Use the `scope-and-quality-guardian` advisor whenever the requested work risks scope creep, new dependencies, public API changes, migrations, or changes to protected areas.

## Non-negotiable engineering rules

- Prefer deletion, reuse, and native language or framework capabilities over new abstractions, wrappers, utilities, dependencies, or configuration.
- Do not add a dependency unless existing project capabilities cannot solve the problem cleanly and the benefit is explicit in the plan.
- Do not replace explicit correct code with clever compressed code that weakens readability, debugging, type safety, error handling, or testability.
- Do not change behavior outside the stated task unless necessary to fix a discovered correctness, security, privacy, or safety issue. Report such changes explicitly.
- Do not suppress failures with broad exception handling, `any`, unsafe casts, skipped tests, disabled lint rules, empty catch blocks, ignored promises, or weakened assertions unless the plan explicitly justifies it.
- Do not claim a test, build, typecheck, lint, migration, deployment, or integration check passed unless it was actually run and its result is reported.
- Preserve backwards compatibility unless `docs/PROJECT_PLAN.md` explicitly authorizes a breaking change.
- Keep comments only when they explain non-obvious intent, constraints, trade-offs, or external behavior. Delete comments that merely restate code.

## Completion standard

A task is not complete until:

- Every applicable acceptance criterion has evidence.
- Relevant tests, typechecks, linting, builds, and required checks have passed, or each failure is clearly reported with cause and owner.
- A fresh review has found no unresolved critical or high-severity correctness issue.
- The final report names changed files, behavior changed, behavior intentionally unchanged, verification run, and remaining risks.

## Required final report

Use this exact structure:

### Summary
- What changed:
- Why it changed:

### Minimality
- Code or dependency reductions made:
- New code, dependency, or abstraction added and why it was unavoidable:

### Verification
- Command: `<command>`
- Result: Pass / Fail / Not run
- Evidence: `<short output or reason>`

### Review findings
- Critical/high issues: None / `<list>`
- Medium/low follow-ups: None / `<list>`

### Plan alignment
- Acceptance criteria satisfied:
- Scope changes or deviations: None / `<list>`
- Remaining risks and assumptions: None / `<list>`
```

---

## How to use the advisors

For a non-trivial change, start Claude Code with a direct request such as:

```text
Read @docs/PROJECT_PLAN.md. Use the plan-governor advisor first. Do not edit files until it returns READY or I explicitly resolve its blocking questions.
```

Then implement only after plan approval:

```text
Implement the approved minimal plan. Keep scope strictly aligned with @docs/PROJECT_PLAN.md. After implementation, use code-auditor and correctness-adversary on the current diff. Fix only verified material findings.
```

Before merging or releasing:

```text
Use test-and-release-verifier and scope-and-quality-guardian against @docs/PROJECT_PLAN.md and the current diff. Do not call this complete unless the release verdict is READY or I explicitly accept each named exception.
```

Use a fresh subagent review before declaring work done, because an independent reviewer has a separate context and is less biased by the implementation path. Claude Code’s documentation also recommends supplying executable verification—tests, builds, linters, scripts, or screenshots—rather than relying on “looks done.” [web:2]

## Strictness and enforcement

These five files provide strong behavioral guidance, but Markdown instructions are not deterministic enforcement. For rules that must run every time—such as formatting, protected-file restrictions, or a mandatory check before a task may end—use Claude Code hooks. Hooks can run commands during lifecycle events and can block an action, whereas `CLAUDE.md` guidance is advisory. [web:2][web:8]

A practical division of responsibility is:

| Need | Best mechanism |
|---|---|
| Persistent project rules and `docs/PROJECT_PLAN.md` discipline | `CLAUDE.md` |
| Reusable specialist analysis and independent review | `.claude/agents/*.md` |
| On-demand repeatable workflow | `.claude/skills/*/SKILL.md` |
| Non-negotiable command enforcement | `.claude/settings.json` hooks |
| High-risk file protection | `PreToolUse` hook |

## Optional minimal hook policy

If the repository has a standard validation command, configure a `Stop` hook to run it, or use a project script that performs the required checks. Keep the hook deterministic and fast; use the advisors for judgment-heavy review. Claude Code supports lifecycle hooks for events including `PreToolUse`, `PostToolUse`, and `Stop`, and hooks can block actions when they return a denial. [web:8]

Do not blindly copy a generic validation command across projects. Put the exact project command in `docs/PROJECT_PLAN.md` and keep commands specific to the detected stack, for example `npm test`, `pnpm lint`, `pytest`, `go test ./...`, or the project’s own verification script.

# Quality Checklist for Applications, Products, and Projects

> Reusable checklist for websites, mobile apps, SaaS products, prototypes, internal tools, and other vibe-coded projects.

## Project Details

- **Project / product:**
- **Version / build:**
- **Environment:**
- **Reviewer:**
- **Review date:**
- **Status:** Not started / In progress / Complete

## Checklist

- [ ] **1. Privacy Policy page** — A current, easy-to-find privacy policy explains what data is collected, why it is used, where it is shared, and how users can contact the business.

- [ ] **2. Terms & Conditions page** — Terms of service are available where applicable and clearly describe acceptable use, limitations, obligations, and dispute or cancellation terms.

- [ ] **3. Cookies Policy** — A cookie policy explains the cookies and similar technologies used, their purpose, and applicable user choices.

- [ ] **4. Cookie consent** — Consent is requested before non-essential cookies, analytics, advertising, or tracking tools run where required. Users can reject or later change preferences.

- [ ] **5. Refund Policy** — A clear refund, cancellation, return, or subscription policy is published where payments are accepted.

- [ ] **6. Form consent** — Forms explain how submitted information will be used. Marketing consent is separate from consent needed to provide the requested service where applicable.

- [ ] **7. Collect only necessary data** — Each field and data point has a legitimate purpose. Remove unnecessary personal, sensitive, or duplicate data collection.

- [ ] **8. Check tracking** — Review analytics, pixels, session recording, advertising tags, and similar tracking. Confirm they are disclosed, consented to where required, and do not collect inappropriate data.

- [ ] **9. Check third-party embeds** — Inventory embedded maps, videos, chat widgets, payment tools, fonts, analytics, and external scripts. Verify privacy, security, accessibility, performance, and consent implications.

- [ ] **10. Fix accessibility** — Review accessibility across the product, including screen-reader support, semantic structure, keyboard navigation, responsive design, readable text, focus states, error messages, and touch targets.

- [ ] **11. Add alt text to images** — Give meaningful images useful alternative text. Mark purely decorative images so assistive technologies can ignore them.

- [ ] **12. Check colour contrast** — Ensure text, icons, form controls, and essential visual information have sufficient contrast and are not communicated by colour alone.

- [ ] **13. Keyboard-friendly forms** — Ensure every form can be completed using a keyboard, has logical focus order, visible focus indicators, clear labels, accessible validation, and understandable errors.

- [ ] **14. Clear button labels** — Buttons and links clearly state the result of the action, such as “Download invoice” instead of “Click here” or a vague icon alone.

- [ ] **15. Remove fake reviews** — Remove fabricated testimonials, invented ratings, misleading endorsements, or reviews that cannot be substantiated. Clearly disclose incentives or partnerships where relevant.

- [ ] **16. Remove false claims** — Remove or correct inaccurate, exaggerated, unverified, or misleading claims about features, pricing, outcomes, security, performance, availability, or comparisons.

- [ ] **17. Business details** — Verify that the business name, legal details where required, contact information, customer-support route, address where required, and payment information are accurate and easy to find.

- [ ] **18. Image copyright** — Confirm that every image, illustration, icon, font, video, and other asset is owned by the project or used under a valid licence. Keep attribution where the licence requires it.

- [ ] **19. DPDP Act compliance** — For projects handling personal data in India, review alignment with the Digital Personal Data Protection Act requirements that apply to the product, including notice, consent, purpose limitation, data minimisation, reasonable security safeguards, grievance handling, and user rights.

- [ ] **20. Flag other risks** — Record any additional legal, security, privacy, accessibility, technical, ethical, operational, commercial, or reputational risk not covered above.

## Findings Log

| No. | Checklist item | Status (Pass / Fail / N/A) | Finding or risk | Owner | Due date | Evidence / link |
|---:|---|---|---|---|---|---|
| 1 | Privacy Policy page |  |  |  |  |  |
| 2 | Terms & Conditions page |  |  |  |  |  |
| 3 | Cookies Policy |  |  |  |  |  |
| 4 | Cookie consent |  |  |  |  |  |
| 5 | Refund Policy |  |  |  |  |  |
| 6 | Form consent |  |  |  |  |  |
| 7 | Collect only necessary data |  |  |  |  |  |
| 8 | Check tracking |  |  |  |  |  |
| 9 | Check third-party embeds |  |  |  |  |  |
| 10 | Fix accessibility |  |  |  |  |  |
| 11 | Add alt text to images |  |  |  |  |  |
| 12 | Check colour contrast |  |  |  |  |  |
| 13 | Keyboard-friendly forms |  |  |  |  |  |
| 14 | Clear button labels |  |  |  |  |  |
| 15 | Remove fake reviews |  |  |  |  |  |
| 16 | Remove false claims |  |  |  |  |  |
| 17 | Business details |  |  |  |  |  |
| 18 | Image copyright |  |  |  |  |  |
| 19 | DPDP Act compliance |  |  |  |  |  |
| 20 | Flag other risks |  |  |  |  |  |

## Final Review

- **Critical risks found:**
- **Required fixes before release:**
- **Risks accepted by:**
- **Final decision:** Approve / Approve with conditions / Recheck after fixes / Reject
- **Reviewer notes:**
