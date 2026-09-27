# Architecture

## Request path

```
Browser ──> Next.js (apps/web) ──/api/* rewrite──> FastAPI (apps/api)
                                                     │
                            get_tenant: JWT (cookie or Bearer) → user → tenant session
                                                     │
                                  router (HTTP only) → service (logic) → Postgres
                                                     │ run_after_commit()
                                                     └──> Celery (Redis) → integrations / ai
```

The browser only talks to the Next.js origin. `next.config.ts` rewrites `/api/*` to the API,
so the session cookie is first-party and the browser's JavaScript never sees the token. Server
components call the API directly (`API_INTERNAL_URL`) and forward the cookie.

## Tenancy

Every row belongs to an agency, and two independent layers keep agencies apart
([ADR 002](decisions/002-tenancy.md)):

1. **ORM layer** (`app/core/tenancy.py`). A request's session is bound to the agency in its
   token. SQLAlchemy events add `agency_id = <current agency>` to every ORM SELECT, UPDATE and
   DELETE on tenant models, lazy loads and refreshes included. They stamp `agency_id` on new
   rows. They refuse rows or attached objects from another agency, ORM `insert()`, bulk update
   by primary key, and changes to `agency_id`. A session with no tenant raises instead of
   returning every agency's rows.
2. **Postgres row-level security.** Each transaction sets `app.agency_id`. The policy on every
   tenant table (`migrations/rls.py`) hides other agencies' rows, even from raw SQL such as the
   pgvector searches coming in C3. The policy has no bypass switch.
   - **Database role.** The API connects as `staffpilot_app`, which is not superuser, not
     BYPASSRLS and owns no tables. Every new connection checks this, and production refuses
     the connection otherwise.
   - **Migrations.** They run as the table owner, which RLS exempts because RLS is enabled but
     not forced.
   - **References.** Foreign keys between tenant tables are composite `(agency_id, id)`, because
     Postgres FK checks ignore RLS.

There is no cross-tenant session. The two lookups that happen before the tenant is known are
small `SECURITY DEFINER` SQL functions called through `cross_tenant_lookup()`:

| Function | Looks up | Returns |
|---|---|---|
| `lookup_login(email)` | a login email | the user id, agency id, password hash and active flag |
| `lookup_invite(token_hash)` | an invite link | the invite id and agency id |

The caller then switches to a tenant session. Tests assert that every table is tenant-scoped
with RLS on, and that every non-public endpoint returns 401 without a session.

## Activity log

`log_activity()` (`app/events/activity.py`) adds an `activities` row in the same transaction as
the change it describes. Actions are named `<entity>.<verb>` (`invite.created`), and the actor is
a user, the system or the AI. The app role can't update or delete activities. In the test suite,
any commit that writes tenant rows without an activity row fails the test.

## Background jobs

Celery with Redis as the broker (`app/workers/celery_app.py`). Services enqueue tasks with
`run_after_commit()`, so a worker never looks for a row that isn't committed yet. Tasks open
their own `tenant_session(agency_id)` and must tolerate a row that no longer exists. Task
arguments are ids, never secrets: link tokens are re-derived in the worker from `SECRET_KEY`
(`derive_url_token()`). Tests run tasks inline (`CELERY_TASK_ALWAYS_EAGER`).

## LLM calls

`app/ai/llm.py` is the only place that calls Claude:

- `complete()` returns plain text. `structured(Schema, ...)` returns a validated Pydantic model:
  the response is constrained to the schema's JSON schema, the stop reason is checked, and one
  retry happens on invalid output.
- The SDK retries 408/409/429/5xx and connection errors with backoff. The timeout and retry
  count come from settings.
- Every call logs the prompt id, model, token usage, latency and request id.
- With the default model (`claude-opus-5`), server-side refusal fallbacks are on: a request
  declined by the safety classifiers is re-run on a fallback model.
- Prompts are versioned files in `app/ai/prompts/` (`name@vN`).

## Email

`app/modules/integrations/email_sender.py`: `console` (logs the message) in development,
`sendgrid` when configured. Invite emails are sent by a Celery task.

## Tests

- Backend: pytest against a real Postgres database (`<db>_test`), recreated and migrated once
  per run and truncated before each test. The app uses the restricted role there too, so RLS is
  exercised exactly as in production.
- Frontend: typecheck and lint.
- End to end: Playwright (`apps/web/tests/e2e`) against a running stack.
