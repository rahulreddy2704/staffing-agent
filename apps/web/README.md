# StaffPilot web

The Next.js 16 (App Router) app: sign-in, signup, invite acceptance and the signed-in shell.

## Run

```bash
npm install
API_INTERNAL_URL=http://localhost:8000 npm run dev   # http://localhost:3000
```

In Docker, `make dev` starts it with `API_INTERNAL_URL=http://api:8000`.

## How it talks to the API

- The browser only calls same-origin `/api/*`. `next.config.ts` rewrites it to
  `API_INTERNAL_URL`.
- The API's httpOnly `sp_session` cookie is therefore first-party, and page scripts never see
  the token.
- Server components call the API directly through `lib/server-api.ts`, forwarding that cookie.
- `proxy.ts` (Next.js 16's name for middleware) sends signed-out visitors of app routes to `/login?next=...`. The `(app)`
  layout then validates the session with `GET /api/v1/auth/me`.

`next build` bakes the rewrite destination into the build, so production images need
`API_INTERNAL_URL` at build time (a Dockerfile build arg).

## Scripts

| Script | What it does |
|---|---|
| `npm run check` | Typecheck and lint (part of `make test`) |
| `npm run build` | Production build (`output: "standalone"`) |
| `npm run test:e2e` | Playwright against a running stack (`E2E_BASE_URL`, default `http://localhost:3000`) |

## Layout

- `app/(auth)`: login and signup
- `app/invite/[token]`: accept an invite
- `app/u/[token]`: unsubscribe from outreach email (public; the link in every outreach email)
- `app/(app)`: signed-in pages
  - `candidates`: search and filters (a plain GET form, state in the URL), `candidates/[id]`
    (profile, resume viewer, timeline), `candidates/import` (upload resumes or a CSV),
    `candidates/imports/[id]` (column mapping and live progress)
  - `jobs`: list and filters; `jobs/new` (paste a job description, fill in a form, or the
    agency's forwarding address); `jobs/[id]` (review, edit, activate, status; the Matches
    tab ranks candidates with reasons, coverage chips and shortlist / reject / contact, and
    contacts the top N by text or email after a review; the Outreach tab lists everyone
    contacted with their latest reply; Screenings and Submittals are filled by later components)
  - `inbox`: conversations by view (needs reply, interested, unread, unknown sender) and
    channel, the open one (`?thread=`) with reply labels to correct and a reply box; both
    refresh every 10 seconds while the tab is visible. With the console SMS backend it can
    simulate an incoming text
  - `settings/outreach`: texting number, postal address, texting hours, limits and templates
    (owners and admins edit; recruiters read)
  - `bench` (Bench Sales): consultants on the bench with status tabs and counts, filters
    (visa, owner, tax terms, minimum days, remote), days on bench, target rate, visa expiry
    warnings, bulk status / owner / remove, and "Add consultants". The sidebar section is
    hidden when the agency turns Bench Sales off (`settings/team`)
- `components/ui`: shadcn/ui
- `lib/api.ts`: client fetch wrapper
- `lib/server-api.ts`: server-side API access
- `lib/candidates.ts`: candidate labels, formatting and the filter-to-query mapping
- `lib/jobs.ts`: job labels, rate formatting, status transitions and filters
- `lib/matching.ts`: match and run types, labels and summaries
- `components/matching`: the Matches tab (run status, views, match cards, reject and
  contact sheets)
- `lib/bench.ts`: bench types, labels, days on bench, target rates, visa warnings and the
  filter-to-query mapping
- `components/bench`: the bench table and bulk actions, filters and status tabs, the "Add
  consultants" sheet, and the Bench card on a candidate's profile
- `lib/outreach.ts`: outreach and Inbox types, labels and the Inbox URL
- `components/outreach`: contact top N and the message sheet, the Outreach tab, the Inbox,
  the candidate's Conversations card, outreach settings and templates, the unsubscribe page
- `components/settings`: the Bench Sales switch
- `tests/e2e`: Playwright specs
