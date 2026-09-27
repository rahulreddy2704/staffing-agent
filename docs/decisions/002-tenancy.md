# 002: Tenant isolation in two layers

**Status:** accepted (C0, 2026-09-27). Revised the same day after a security review.

## Decision

One shared schema, with `agency_id` on every table, enforced twice.

### 1. ORM layer

- Sessions are bound to an agency: `tenant_session()`, or the `Tenant` dependency in routers.
- SQLAlchemy events add the agency filter to every ORM SELECT, UPDATE and DELETE, including
  lazy loads and refreshes, and set `agency_id` on inserts.
- The events refuse:
  - rows and attached objects that belong to another agency;
  - ORM `insert()`;
  - bulk update by primary key;
  - any change to `agency_id`.
- Without a tenant, a query on a tenant table raises.

### 2. Postgres row-level security

- On every tenant table, a policy compares the row's agency with the transaction's
  `app.agency_id`. There is no bypass switch.
- The API's database role has none of the privileges that would get around it. It is not
  superuser, not BYPASSRLS, and owns no tables. The API checks this on every new connection
  and refuses in production.
- The table owner is exempt, because RLS is enabled but not forced. That's how migrations work.
- Foreign keys between tenant tables are composite: `(agency_id, x_id) → target(agency_id, id)`.
  Postgres FK checks ignore RLS, so a plain FK would accept another agency's id and reveal
  that it exists.

**Cross-tenant reads** exist only as named `SECURITY DEFINER` functions, created in migrations
and called through `cross_tenant_lookup()`. Each one takes a key known before login and
returns just enough to find the tenant:

| Function | Takes | Returns |
|---|---|---|
| `lookup_login` | email | user id, agency id, password hash, active flag |
| `lookup_invite` | token hash | invite id, agency id |

The caller then switches to a tenant session.

## Why

Leaking one agency's candidates to another is the worst failure this product can have. The ORM
layer catches the common mistake, a forgotten filter. RLS catches what the ORM can't see: raw
SQL (pgvector similarity in C3, analytics in C7) and new code that forgets the rules.

## Revision after review

The first version had two escape hatches:
- The RLS policy accepted `app.bypass_rls = on`, which any role can set, so one SQL-injection
  bug could have exposed every tenant.
- A general `system_session()` switched off both layers, so one misused call could have too.

Both are gone. Cross-tenant access is now limited to the specific lookup functions, and the app
role can't turn RLS off.

## Alternatives rejected

- ORM filtering only: raw SQL would depend on every developer remembering the filter.
- Schema or database per agency: much heavier migrations and pooling, for isolation that RLS
  already gives us at this scale.

## Enforced by tests

Covered in `tests/core/test_tenancy_orm.py`, `tests/core/test_tenancy_rls.py` and
`tests/modules/auth/test_tenant_isolation.py`:
- Every mapped model is tenant-scoped.
- Every table has RLS and a `tenant_isolation` policy.
- The app role passes `database_role_problems()`.
- `set_config('app.bypass_rls', ...)` changes nothing.
- References can't point into another agency.
- The captured SQL of reads, lazy loads, updates and deletes all carry the agency filter.
- Every non-public endpoint returns 401 without a session.

## Limits

- Code that can run arbitrary SQL as the app role (SQL injection) could still set
  `app.agency_id` to another agency's id, if it knows that UUID. Parameterized queries remain
  the defense.
- For C3: pgvector's approximate indexes filter after the search, so with RLS a small agency can
  get fewer than k results. Plan for iterative scans, or an explicit `agency_id` predicate plus
  a partial or partitioned index.
