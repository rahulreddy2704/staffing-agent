# StaffPilot developer commands. Needs Docker (with Compose v2) and GNU make.
COMPOSE ?= docker compose
API_RUN = $(COMPOSE) run --rm api

.DEFAULT_GOAL := help
.PHONY: help dev web-reset down logs test test-api test-web e2e migrate migration seed eval-parsing eval-jobs eval-matching eval-tailoring eval-replies eval-submittal lint shell

help:
	@echo make dev        - build and start db, redis, api, worker, beat and web
	@echo make down       - stop everything
	@echo make web-reset  - drop the Next dev cache and restart web, fixes stray 404s
	@echo make logs       - follow the logs of every service
	@echo make test       - backend tests plus frontend typecheck and lint
	@echo make e2e        - browser tests against the running stack
	@echo make migrate    - apply database migrations
	@echo make migration m=... - create a migration from model changes
	@echo make seed       - load demo data
	@echo make eval-parsing - resume parsing accuracy on 50 fixtures (real Claude calls)
	@echo make eval-jobs  - job order parsing accuracy and speed on 20 fixtures (real Claude calls)
	@echo make eval-matching - matching quality on 10 fixture jobs (AI ranking when a key is set)
	@echo make eval-tailoring - tailored resumes invent nothing, on 20 fixtures (real Claude calls)
	@echo make eval-replies - reply classification accuracy on 64 labelled replies (real Claude calls)
	@echo make eval-submittal - submittal packs invent nothing and build in under 30s, on 20 fixtures (real Claude calls)
	@echo make lint       - lint the backend
	@echo make shell      - open a shell in the api container

dev:
	$(COMPOSE) up --build --detach --wait
	@echo Web: http://localhost:3000  API docs: http://localhost:8000/api/docs

# The Next dev cache lives in an anonymous volume that outlives the container. On a bind
# mount it can go stale and stop serving nested routes, which shows up as 404s.
web-reset:
	$(COMPOSE) exec web rm -rf /app/.next/dev /app/.next/cache
	$(COMPOSE) restart web

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

test: test-api test-web

# Runs against a throwaway <db>_test database; your dev data is untouched.
test-api:
	$(API_RUN) pytest

test-web:
	$(COMPOSE) run --rm --no-deps web npm run check

# Needs `make dev` first. Installs the Playwright browser on first use.
e2e:
	cd apps/web && npx playwright install chromium && npx playwright test

migrate:
	$(API_RUN) alembic upgrade head

migration:
	$(API_RUN) alembic revision --autogenerate -m "$(m)"

seed:
	$(API_RUN) python /scripts/seed.py

# Needs ANTHROPIC_API_KEY. Uses a throwaway <db>_eval database.
eval-parsing:
	$(API_RUN) python /scripts/eval_resume_parsing.py

# Needs ANTHROPIC_API_KEY. Writes nothing to the database.
eval-jobs:
	$(API_RUN) python /scripts/eval_job_parsing.py

# Ranks with the AI and embeddings when ANTHROPIC_API_KEY / VOYAGE_API_KEY are set, by rules
# otherwise. Uses a throwaway <db>_eval database.
eval-matching:
	$(API_RUN) python /scripts/eval_matching.py

# Needs ANTHROPIC_API_KEY. Writes nothing to the database.
eval-tailoring:
	$(API_RUN) python /scripts/eval_tailoring.py

# Needs ANTHROPIC_API_KEY. Writes nothing to the database.
eval-replies:
	$(API_RUN) python /scripts/eval_reply_classification.py

# Needs ANTHROPIC_API_KEY. Writes nothing to the database.
eval-submittal:
	$(API_RUN) python /scripts/eval_submittal.py

lint:
	$(COMPOSE) run --rm --no-deps api ruff check .

shell:
	$(API_RUN) bash
