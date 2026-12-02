# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Coterie helps a group of people (**a party**) rank, queue and coordinate watching movies and TV: **Rankings** (0–10 scores per person, TV per season), **the Deck** (shared queue with upvotes), **Random Select** (from the deck, or something new from Plex/TMDB) and **Sync** (ready check → countdown → everyone presses play). It started as a web version of the "Brittany & Joe Movie Tracker" Notion database and imports it. Architecture mirrors zollo/navi.

## Commands

Full stack (Docker; `docker-compose.override.yml` is auto-merged for hot reload):
```bash
make up                      # creates .env from .env.example if missing, then compose up --build
docker compose -f docker-compose.yml up --build   # prod-like, no dev override
```

Backend (`cd backend`):
```bash
pip install ".[dev]"
ruff check .
pytest -q                                        # SQLite; no services needed
COTERIE_TEST_DATABASE_URL=postgresql+asyncpg://coterie:coterie@localhost:5432/coterie pytest -q   # same suite on Postgres
pytest tests/test_sync.py::test_ready_check_and_countdown
alembic upgrade head && alembic check            # migrations apply and match the models
python -m app.openapi_export ../docs/openapi.json --mcp-tools ../docs/mcp-tools.json   # or `make openapi`
python -m app.manage import-notion FILE --party ID --as EMAIL [--dry-run]
uvicorn app.main:app --reload
```

Frontend (`cd frontend`):
```bash
npm install
npm run dev          # Vite on :5173; set VITE_API_BASE_URL=http://localhost:8000
npm run build        # tsc (strict, noUnused*) + vite build
npm test             # vitest
```

## Architecture

**Services:** `backend` (FastAPI, REST at `/api`), `frontend` (React/Vite SPA served by nginx), Postgres. No queue/worker, no websockets.

**Shared code** comes from the `zollo-platform` package (zollo/platform `python/`, installed from its GitHub release wheel): errors, the DB session, model helpers, passwords/JWT/API keys, the bearer-auth dependencies, health routes, the at-rest `SecretBox`, JSON logging with request ids + Prometheus `/metrics` (`install_observability`), the OpenAPI-generated MCP server (`OpenAPIMCP`) and the OpenAPI export CLI. Coterie's modules (`core/errors.py`, `db.py`, `core/security.py`, `api/deps.py`, `mcp_server.py`, `openapi_export.py`) are thin wrappers that keep the old names; guest tokens, magic links and `get_actor` stay Coterie's own. Fix shared behaviour in zollo/platform and bump the wheel version here.

**Service layer.** `app/services/*` hold all logic and permission checks and raise `core/errors.CoterieError` subclasses; routes (`app/api/routes/*`) stay thin and an exception handler in `main.py` maps errors to HTTP. `docs/openapi.json` and `docs/mcp-tools.json` are the published contract (CI fails if stale; `make openapi`).

**Data model** (`models/party.py`): `parties` (name, leader, `services` JSON, `allow_series_ratings`, `countdown_seconds`, Plex URL + Fernet-encrypted token) → `party_members` (optional `user_id`: no user = a **placeholder** the leader rates for until it's claimed by email; role `leader|member|guest`; guests have `expires_at`) and `invite_links` (magic links: `cti_` token, SHA-256 at rest, role guest|member, expiry, max uses). `entries` (kind movie|tv, title, season, status `deck|watched|abandoned`, service, tags, poster, `external_id` = `notion:<page id>` for re-imports) → `ratings` (member, score 0–10 one decimal) and `deck_votes`. `watch_sessions` → `session_participants` (ready flag, `last_seen_at`). `server_settings` (`models/server_settings.py`): one row (id 1) of admin overrides, NULL = use the env var.

**Who can do what** (`services/party_service.py`): every route resolves an `Actor` (a user, or a guest token) and `membership()` returns 404 to non-members. `require_member` excludes guests; `require_leader` for settings, people, links, import, Plex. Guests only see watched titles and use Sync. TV entries need a season unless `allow_series_ratings`. Titles on the deck can't be rated; marking watched clears votes. **Admins** (`users.is_admin`) pass `require_leader` in every party (`is_leader()`; `PartyRead.can_manage`); an admin who isn't a member gets an unsaved stand-in leader row (`is_admin_proxy`, `PartyRead.admin_view`) that records no author (`author_id()`) and is refused by `require_seat` for ratings, votes and sync. Never compare `me.role` to leader directly; use `is_leader(me)`.

**Admin dashboard** (`/api/admin/*`, `services/admin_service.py`, SPA `/admin`): accounts CRUD (admins can't demote, turn off or delete themselves; deleting a user turns their member rows into placeholders and promotes an heir where they led alone), all parties, stats, and **server settings** (`services/server_settings.py`): registration, guest link limit, TMDB key/region, Notion token, shared Plex URL/token. Env vars are defaults, the DB row overrides, null clears. `server_settings.refresh` is a router dependency (every router but health; `public_config` takes it explicitly) that sets a ContextVar per request; integrations read `server_settings.current()`, never `settings.tmdb_api_key` etc. A party's own Plex beats the shared one (`plex_service._connection`). **Bootstrap admin:** `COTERIE_ADMIN_EMAIL`/`_PASSWORD`/`_NAME`, applied in the app lifespan (`user_service.ensure_bootstrap_admin`): creates the account or promotes an existing one, never resets its password; that email also counts as an `ADMIN_EMAILS` entry.

**Guests:** accepting a guest link creates a guest member and returns a JWT with `typ: "guest"`, `sub` = member id, `pid` = party id, expiring with the link. `user_service.resolve_token` rejects guest tokens; `deps.get_actor` accepts both. The SPA keeps it in localStorage (`coterie_guest`); a signed-in user's token wins.

**Sync** (`services/sync_service.py`): a DB-backed state machine re-evaluated on every read and heartbeat, so any replica can serve it. lobby → (all *active* participants ready) → countdown with `play_at` → playing; un-ready or a newcomer drops back to lobby. Active = heartbeat within `ACTIVE_SECONDS` (12). Clients POST presence every 2s and use `server_now` to correct their clock. Tests patch `sync_service._now`.

**Random** (`entry_service.random_pick`): deck mode uses `rng.choices` weighted by 1 + votes; discover mode draws from the party's Plex libraries, else TMDB discover filtered by the party's services' TMDB provider ids (`services/catalog.py`), skipping titles the party already has. `catalog.py` is mirrored in `frontend/src/lib/services.ts` (a vitest checks it).

**Notion import** (`services/notion_import.py`): CSV export, JSON rows, Notion API page objects, or `NOTION_TOKEN` + database id (paginated query). Columns: Title, Type, Season, Status (✅ watched, ❌ abandoned, ⏹️/empty deck; empty with real ratings = watched), Service, Tags, Year, Watched Date, Release Date, Duration, Notes, and any `<Name>’s Rating` column (mapped to a member by name, or a new placeholder; 0s on unwatched rows are ignored). Upserts by `external_id`, else (kind, normalized title, season). `dry_run` previews.

**Integrations:** Plex (`plex_service.py`, per party, `transport` hook for tests), TMDB (`tmdb_service.py`, `TMDB_API_KEY`), Notion (`NOTION_TOKEN`). All optional; tests mock them via `httpx2.MockTransport`.

**Auth & API keys:** email + password, `Authorization: Bearer <session JWT>`. `ALLOW_REGISTRATION` toggles sign-up. API keys (`cot_` + random, SHA-256 at rest) work anywhere a session works except key management and password change (`deps.get_session_user`).

**MCP server** (`app/mcp_server.py`, mounted at `/mcp`): tools are **generated from `app.openapi()`**, one per `operationId`, and a call runs the real route in-process with the caller's bearer. A new route is a new tool; give it an `operation_id` and a docstring. Anything that shouldn't be a tool goes in `EXCLUDED` with a reason (invite accept/preview, sync heartbeat). The generator itself is `zollo_platform.mcp`; `mcp_server.py` only holds Coterie's instructions, exclusions and options. Routes under `/api/admin/` are only listed for admins. `docs/mcp-tools.json` is the published list.

**Frontend:** routes in `App.tsx`: `/`, `/login`, `/register`, `/join/:token`, `/parties`, `/p/:partyId/{rankings,deck,random,sync,settings}` (guests get rankings + sync), `/account`, `/integrations`, `/admin` (admins). `pages/party/PartyLayout.tsx` loads the party and passes it down via outlet context (`useParty()`). Dark-only cinematic theme in `index.css` (velvet `--velvet`/`--primary`, gold `--gold`, Bebas Neue display + Inter, film grain overlay); fonts self-hosted via Fontsource. Mobile-first: bottom tab bar under 760px, 44px targets, 16px inputs. The SPA calls relative `/api`; nginx proxies `/api`, `/mcp`, `/docs`, `/redoc`, `/openapi.json` to `backend:8000`.

**Branding:** the logo is a white film reel with a gold play button on a velvet-red rounded square (`public/icons/logo.svg`, rendered to `logo-256.png`, favicon, apple-touch-icon, PWA icons).

**Build info:** `APP_VERSION`/`GIT_COMMIT`/`BUILD_TIME` build-args are baked into both images, surfaced by `GET /api/build-info` and the Account page. Keep these ARGs late in the Dockerfiles.

## Gotchas

- **Tests** run the real app on SQLite with `NullPool` (`DB_NULL_POOL`). Set `COTERIE_TEST_DATABASE_URL` to run the same suite on Postgres (CI does).
- After `commit()`, `await db.refresh(obj)` before returning ORM rows (server-side `updated_at` would otherwise lazy-load outside the async greenlet).
- Use `result.all()`, not `.tuples()`, on async results.
- Don't annotate 204 routes with `-> None`; return `Response(status_code=204)`.
- bcrypt ≥ 5 raises on passwords > 72 bytes; `zollo_platform.security` truncates explicitly.
- SQLAlchemy relationship forward refs stay quoted; ruff `UP037` is intentionally ignored.
- Starlette's `TestClient` needs `httpx2` (a runtime dependency, also used for Plex/TMDB/Notion).
- Changing `SECRET_KEY` makes stored Plex tokens unreadable (they're encrypted with a key derived from it); leaders re-enter them.
- **TypeScript:** import `type FormEvent` / `type ReactNode` from `react`; don't use the `React.*` namespace.
- **Healthchecks:** frontend checks must hit `127.0.0.1`, not `localhost`.

## CI, releases & conventions

`.github/workflows/ci.yml` is assembled from the zollo/platform reusable workflows (`@main`): backend (`python-ci`: ruff, pytest on SQLite, the `docs/` drift check, pip-audit, plus a Postgres job with migrations + `alembic check` + pytest), frontend (`frontend-ci`: build, vitest, npm audit), smoke (`compose-smoke`: the base compose boots the whole stack; coterie's checks cover health, the nginx proxy, SPA fallback for deep and magic links, `/openapi.json`, MCP 401), chart-lint and security (gitleaks, CodeQL; a release needs it green). Audits are advisory for now. **Only on push to `main`:** `version` (`release`) computes the next semver and creates a GitHub release; `api-spec` (coterie's own job) attaches the versioned OpenAPI spec and MCP tool list; `images` builds `ghcr.io/zollo/coterie-backend`/`-frontend`, scans them with Grype, signs them with cosign, attests provenance and attaches SBOMs, then tags `latest`/`X.Y.Z`/`X.Y` (`sha-<short>` first); `chart` (`chart-publish`) publishes the Helm chart. Change shared CI behaviour in zollo/platform, not here.

The repo is **squash-merge only**, with the squash commit title = PR title, a Conventional Commit (`feat:` → minor, `fix:`/other → patch, `!` → major). See `CONTRIBUTING.md`.

## Deployments

- `docker-compose.yml` (+ dev override) — local/dev; builds images from source.
- `deploy/truenas/` — TrueNAS SCALE compose using the published GHCR images; only the frontend port (default 30084) is published.
- `charts/coterie/` — Helm chart, published to `oci://ghcr.io/zollo/charts/coterie`. Names, labels, Services, PodDisruptionBudgets and the optional `metrics.serviceMonitor` come from the `zollo-app` library chart (zollo/platform `charts/zollo-app`); the Postgres pod uses `stablePodLabels`, so a release doesn't restart the database. Run `helm dependency build charts/coterie` before `helm lint` or `helm template`. The backend runs `alembic upgrade head` in an init container and can scale horizontally.
- Homelab: Argo CD apps in zollo/homelab-k8s `gitops/apps/coterie/{dev,prod}` (dev follows the newest release, prod is pinned).
- Long-form documentation lives in Notion (linked from the README); keep the README brief and this file current.

<!-- zollo-platform:begin (managed by zollo/platform tools/bootstrap; edit there) -->
## Zollo Platform

This repo is one of the Zollo Platform apps; shared patterns, workflows and Claude skills live in
[zollo/platform](https://github.com/zollo/platform). Long-form docs are in Notion (Homelab →
Zollo Platform). Write new code in Python unless this repo is already another language.

- **Before opening a PR, run the `zollo-pr-ready` skill**: repo checks → two-axis code review
  (`mattpocock-skills:code-review`, standards + spec, against `origin/main`) plus the built-in
  bug-focused `/code-review` → fix every reasonable finding and re-commit until clean → open the
  PR with a "Review" section listing what was fixed or skipped. Copilot review is not used.
- The `claude-review` check re-runs the review on every PR and posts one comment; address its
  reasonable findings the same way.
- PR titles are Conventional Commits (squash merge; the title drives the release version).
- Dependency updates come from Renovate (`renovate.json` extends the platform preset).
- Files marked "Managed by zollo/platform tools/bootstrap" are regenerated by that script; change
  them in zollo/platform.

## Agent skills

### Issue tracker

GitHub Issues for this repo, through `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`,
`wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root, created when needed. See
`docs/agents/domain.md`.
<!-- zollo-platform:end -->
