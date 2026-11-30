<p align="center">
  <img src="frontend/public/icons/logo-256.png" alt="Coterie logo" width="128" height="128">
</p>

<h1 align="center">Coterie</h1>

<p align="center">
  <strong>Rank, queue and sync movie night with your people.</strong><br>
  Self-hosted, open source, and yours.
</p>

<p align="center">
  <a href="https://github.com/zollo/coterie/actions/workflows/ci.yml"><img src="https://github.com/zollo/coterie/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/zollo/coterie/releases"><img src="https://img.shields.io/github/v/release/zollo/coterie" alt="Latest release"></a>
</p>

---

Coterie is for the people you watch movies and TV with. Start a **party**, score
everything you watch, keep one shared queue of what's next, let it pick for you
when nobody can decide, and count down together so everyone presses play at the
same moment, in the same room or not. It began as a web version of a Notion
movie tracker, and it imports one.

<p align="center">
  <img src="docs/images/rankings.jpg" alt="A party's rankings" width="720">
</p>

## Features

**Parties**
- A party is a group that watches together. The leader names it, picks the
  streaming services it uses (Netflix, Prime Video, Hulu, Max, Disney+, Apple TV+,
  Paramount+, Peacock, rentals, theaters) and can connect a **Plex** server.
- Leaders add people by email, or by name only (a placeholder they rate for
  until that person signs up and claims their scores).
- **Magic links** let guests in without an account, for as long as the link
  lasts: they see the rankings and join syncs. Member links add someone's account.

**Rankings**
- Everyone scores a title from **0** (didn't watch, or fell asleep) to **10**
  (greatest of all time), to one decimal. Coterie shows each person's score and
  the party average, sorted however you like.
- TV is ranked season by season; leaders can allow whole-series ratings.

**The Deck**
- A shared queue for what's next. Anyone in the party can add to it (with title
  search from Plex and TMDB), and upvotes float favorites to the top.

**Random Select**
- Draw from the deck (each upvote is an extra ticket), or find **something new**:
  a title that isn't on the deck and that you've never watched, from your Plex
  libraries or from TMDB filtered to the party's services.

**Sync**
- Open a sync for the title you picked. Everyone taps **ready**; once the whole
  room is ready a countdown rolls (with beeps), and at zero everyone is told to
  press play. Clocks are corrected against the server, so it lines up across
  phones, laptops and TVs. Finish it and the title moves to the rankings.

**Import from Notion**
- Upload the CSV export (or JSON) of a Notion movie tracker, or import straight
  from the Notion API. A preview shows what will be created and lets you map
  each *“Name’s Rating”* column to a party member before anything is saved.
  Importing again updates titles in place.

**Works with your AI assistant**
- Create an API key under **AI tools** and connect Claude, GitHub Copilot in
  VS Code, Cursor or any MCP client. Then just ask: “what are our ten best
  movies?” or “add Weapons to the deck”.
- The MCP server is generated from the REST API, so every new API feature shows
  up as a tool automatically.

<p align="center">
  <img src="docs/images/sync.jpg" alt="A sync counting down on a phone" width="300">
</p>

## Self-hosting

Coterie is a FastAPI backend, a React app served by nginx, and Postgres. Images are
published to GHCR as `ghcr.io/zollo/coterie-backend` and `ghcr.io/zollo/coterie-frontend`
for every release.

### Docker Compose

Configure first, then start. Postgres takes its password from `.env` on the
very first start only, so set it before you bring the stack up.

```bash
git clone https://github.com/zollo/coterie.git && cd coterie
cp .env.example .env        # then edit .env (see the table below)
docker compose -f docker-compose.yml up -d --build
```

Open http://localhost:8080, choose **Start a party**, and sign up.

Pass `-f docker-compose.yml` for a real deployment: plain `docker compose up`
(and `make up`) also loads `docker-compose.override.yml`, a development setup
with hot reload that points the browser at `http://localhost:8000` and won't
work behind a public hostname.

Settings to review in `.env`:

| Setting | What it does |
|---|---|
| `SECRET_KEY` | Signs sign-in sessions. Use a long random string (`openssl rand -hex 32`). |
| `POSTGRES_PASSWORD` | Database password. Set it before the first start; changing it later doesn't change the existing database's password. |
| `COTERIE_PUBLIC_URL` | The address people use, e.g. `https://coterie.example.com`. |
| `COTERIE_ADMIN_EMAIL` / `COTERIE_ADMIN_PASSWORD` | The first admin, created when the backend starts. Admins get the Admin dashboard. |
| `ALLOW_REGISTRATION` | `false` stops new sign-ups once your own accounts exist. |
| `TMDB_API_KEY` | Optional. Posters, title search and “something new” picks by streaming service. |
| `NOTION_TOKEN` | Optional. Import straight from a Notion database (CSV upload works without it). |
| `MAX_GUEST_LINK_HOURS` | The longest a guest magic link may last (default 14 days). |

Registration, the guest link limit, TMDB, Notion and a shared Plex can also be
changed by an admin in the app (**Admin → Settings**); values saved there win.
Every option is documented in [`.env.example`](.env.example). The frontend
proxies `/api` to the backend, so only one port needs to be published; put
your own HTTPS reverse proxy in front of it.

### TrueNAS SCALE

[`deploy/truenas/`](deploy/truenas/) has a compose file that uses the prebuilt
images and keeps Postgres on a dataset you can snapshot. See its
[README](deploy/truenas/README.md).

### Kubernetes (Helm)

The chart needs `SECRET_KEY` and `POSTGRES_PASSWORD`, either from a Secret you
create or from `secrets` in your values:

```bash
kubectl create secret generic coterie-secrets \
  --from-literal=SECRET_KEY="$(openssl rand -hex 32)" \
  --from-literal=POSTGRES_PASSWORD="$(openssl rand -hex 16)"

helm install coterie oci://ghcr.io/zollo/charts/coterie --version <release> \
  --set existingSecret=coterie-secrets
```

The chart runs database migrations on start and scales the backend
horizontally (sync state lives in Postgres, so any replica can serve it). Its
Ingress sends `/api`, `/mcp`, `/docs`, `/redoc` and `/openapi.json` to the
backend. Add `TMDB_API_KEY` and `NOTION_TOKEN` to the Secret to turn those on,
and `COTERIE_ADMIN_EMAIL` + `COTERIE_ADMIN_PASSWORD` for the first admin.
See [`charts/coterie/values.yaml`](charts/coterie/values.yaml) for every option.

### Plex

Each party can connect a Plex server (Settings → Plex: the server URL and an
`X-Plex-Token`), and an admin can set a shared one for parties that don't
(`PLEX_URL`/`PLEX_TOKEN`, or Admin → Settings). Tokens are stored encrypted. The backend calls Plex directly,
so it must be able to reach that URL; on Kubernetes that may mean allowing
egress to your LAN.

### Admins

Admins are regular users who can also manage every party and use the **Admin**
dashboard: people (add, edit, turn off, delete), sign-up on/off, integrations and
server statistics. The first one comes from `COTERIE_ADMIN_EMAIL` and
`COTERIE_ADMIN_PASSWORD`; grant more in the dashboard, with `ADMIN_EMAILS`, or
from the backend container:

```bash
python -m app.manage admin you@example.com
```

### Importing from the command line

```bash
python -m app.manage import-notion tracker.csv --party <party id> --as you@example.com --dry-run
```

## API and MCP

Everything the web app does goes through a REST API under `/api`. Interactive
docs are served at `/docs`, and the OpenAPI spec is in
[`docs/openapi.json`](docs/openapi.json) and attached to each release.

The same operations are an [MCP](https://modelcontextprotocol.io) server at
`/mcp` (streamable HTTP). Each tool is a REST operation, named after its
`operationId`, generated from the OpenAPI schema at startup, and calling it runs
that route. The tool list is published in
[`docs/mcp-tools.json`](docs/mcp-tools.json); CI fails if it's out of date.

Authenticate scripts and AI tools with a personal API key (`cot_…`, created
under **AI tools** in the app): send `Authorization: Bearer <key>`. Clients
that only take a URL, like claude.ai connectors, can use `/mcp?key=<key>`
instead. Keys are stored hashed, shown once, and can't create more keys or
change your password.

```bash
claude mcp add --transport http coterie https://coterie.example.com/mcp \
  --header "Authorization: Bearer cot_…"
```

## Development

```bash
cd backend && pip install ".[dev]" && ruff check . && pytest -q
cd frontend && npm install && npm run build && npm test
```

See [CLAUDE.md](CLAUDE.md) for commands and architecture notes, and
[CONTRIBUTING.md](CONTRIBUTING.md) for branching and PR-title rules (squash
merges, Conventional Commits drive the release version). Longer design notes,
the data model and the roadmap live in
[Notion](https://app.notion.com/p/4221d6dd324881f9bc57f5611fb8bfb7).

**Stack:** FastAPI · SQLAlchemy 2 (async) · Alembic · Postgres · React + Vite +
TypeScript · nginx · Docker Compose · Helm
