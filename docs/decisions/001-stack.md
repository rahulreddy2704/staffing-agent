# 001: Stack details fixed in C0

**Status:** accepted (C0, 2026-09-27)

The plan fixed the stack. C0 settled the details it left open:

- **Python dependencies:** uv with a committed `uv.lock`, in Docker, CI and locally. Python 3.12
  (`.python-version`); Docker and CI use the `python:3.12-slim` image.
- **Database access:** synchronous SQLAlchemy 2.1 with psycopg 3. FastAPI runs sync endpoints
  in its threadpool, and Celery tasks share the same session code. No asyncio split.
- **Background jobs:** Celery 5 with Redis as the broker; results are ignored.
- **Auth:** our own JWT (PyJWT, HS256) and Argon2id (argon2-cffi), not Clerk. See ADR 003.
- **LLM:** the Anthropic Python SDK 1.x behind `app/ai/llm.py`. The default model is
  `claude-opus-5`, configurable with `LLM_MODEL`.
- **Email:** SendGrid over plain HTTP behind `integrations/email_sender.py`, with a console
  backend for development.
- **Frontend:** Next.js 15 at first (pinned below 16), React 19, Tailwind 4, shadcn/ui,
  Playwright. Upgraded to Next.js 16.3.6 on 2026-09-28 (see ADR 004).

## Deferred

- The `vector` extension is created with the first table that needs it (C1), not in C0.
- S3 storage (`core/storage.py`) arrives with resume upload in C1.
