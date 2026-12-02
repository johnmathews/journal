# Deployment

## Overview

The journal-webapp is a static SPA served by nginx. In production it runs as a Docker container alongside journal-server and ChromaDB on the media VM.

## Docker Image

Built by GitHub Actions on push to `main` and pushed to `ghcr.io/johnmathews/journal-webapp`.

The image uses a multi-stage build:

1. **Build stage** (Node 22 alpine): installs deps, runs `npm run build`
2. **Production stage** (nginx alpine): serves the built static files

No secrets are baked into the image. Auth is now cookie-based (sessions issued by `journal-server`), so the webapp container has no auth secret to inject. See `docs/auth.md`.

## nginx Configuration

The `nginx.conf` handles these concerns:

- **SPA routing**: All non-file routes serve `index.html` (Vue Router handles client-side routing)
- **API proxy**: `/api/*` requests are proxied to journal-server (`http://journal-server:8400`)
- **Static asset caching**: Files under `/assets/` get 1-year cache headers (Vite hashes filenames)
- **The visitor's address**: `real_ip_header CF-Connecting-IP`, trusted only from the cloudflared host, so
  `$remote_addr` and the `X-Real-IP` header sent to the server hold the visitor
- **Rate limits**, keyed on that address; over a limit nginx answers 429:
  - `auth`: POSTs under `/api/auth/` (sign-in, registration, password reset, logout, API keys), 10 a minute with a
    burst of 5, across those paths together. Other methods there, such as `GET /api/auth/me`, are not counted.
  - `api`: every `/api/` request, 20 a second with a burst of 100, wide enough for a page load's parallel requests
    and the jobs page's polling.
  - `search`: `GET /api/search`, 10 a minute with a burst of 10. Each query costs an embedding and a reranker call,
    and it is the one paid call a demo account can make. The webapp searches on submit, sort change and paging only.
  - The server keeps its own limit on the four anonymous auth POSTs
    ([`server/docs/auth.md`](../../server/docs/auth.md)); nginx's applies first.
- **Security headers** on every response: `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, and `server_tokens off`. nginx drops
  server-level `add_header`s in a location that sets its own, so `/config.js`, `/index.html` and `/assets/` repeat
  them. A full CSP is still open (server `docs/security-roadmap.md`, #9).

To check a deployed container: `docker exec journal-webapp nginx -T` shows the zones, and
`curl -s -D - -o /dev/null http://localhost:8402/` shows the headers.

In production, nginx proxies API requests directly to the journal-server container. No CORS configuration is needed because the browser sees the same origin for both the webapp and the API.

During development, Vite's dev server proxy serves the same purpose (see `vite.config.ts`).

## docker-compose Stack

The `docker-compose.yml` defines the full stack for local or VM deployment:

| Service            | Image                                         | Port | Purpose                                               |
| ------------------ | --------------------------------------------- | ---- | ----------------------------------------------------- |
| `webapp`           | `ghcr.io/johnmathews/journal-webapp:latest`   | 8402 | Vue SPA (nginx)                                       |
| `journal-server`   | `ghcr.io/johnmathews/journal-server:latest`   | 8400 | Backend (MCP + REST API)                              |
| `journal-chromadb` | `ghcr.io/johnmathews/journal-chromadb:latest` | 8401 | Custom ChromaDB image (curl baked in for healthcheck) |

### Environment Variables

The journal-server container needs these environment variables. The compose file interpolates them from a `.env`
file placed next to `docker-compose.yml` (see `.env.example`); `JOURNAL_SECRET_KEY` fails fast at `docker compose up`
if unset.
**Required:**

| Variable             | Description                                                                                    |
| -------------------- | ---------------------------------------------------------------------------------------------- |
| `JOURNAL_SECRET_KEY` | Server signing key for sessions and password-reset tokens. Server refuses to start without it. |
| `ANTHROPIC_API_KEY`  | For entity extraction, mood scoring, search reranking, and Anthropic OCR (when selected).      |
| `OPENAI_API_KEY`     | For transcription (default) and embeddings.                                                    |
| `GOOGLE_API_KEY`     | For Gemini OCR (the prod default) and/or Gemini transcription.                                 |

**Optional:**

| Variable            | Description                                                                                                                                                                                                                     |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MCP_PORT`          | Port the server binds. Defaults to 8000 in the server; the compose file sets it to 8400 to match the port mapping and nginx proxy.                                                                                              |
| `DB_PATH`           | SQLite database path inside container.                                                                                                                                                                                          |
| `CHROMADB_HOST`     | ChromaDB hostname (`journal-chromadb` in compose).                                                                                                                                                                              |
| `CHROMADB_PORT`     | ChromaDB port (8000 internal).                                                                                                                                                                                                  |
| `OCR_PROVIDER`      | `gemini` (prod default) or `anthropic`.                                                                                                                                                                                         |
| `OCR_DUAL_PASS`     | When `true`, both providers run on every page (prod runs `true`).                                                                                                                                                               |
| `MCP_ALLOWED_HOSTS` | Comma-separated list of Host header values the server will accept (DNS rebinding protection). Must include the public hostname the browser uses to hit the webapp, because nginx forwards the client's `Host` header unchanged. |
| `API_CORS_ORIGINS`  | Not needed in production (nginx proxies same-origin).                                                                                                                                                                           |

See `../../server/docs/configuration.md` for the full env-var reference, including `REGISTRATION_ENABLED`, `SMTP_*`,
mood-scoring config, and runtime-toggleable settings.

The webapp container has **no required environment variables**. The API URL is baked into nginx as a proxy rule. Auth
is cookie-based (sessions), so there is no client-side bearer token to inject.

## Runtime token injection (legacy — no-op)

> **Status:** retired 2026-04-15 when multi-user auth shipped. The `docker/40-journal-config.sh` entrypoint hook and
> the `public/config.js` stub still exist as committed no-ops so old image layers do not fail on missing files. The
> only thing the script logs today is `40-journal-config: no-op (cookie-based auth, no token injection needed)`.

Historical context: the original deployment used a single `JOURNAL_API_TOKEN` bearer that was injected at container
startup into a `window.__JOURNAL_CONFIG__` global. That model was replaced by per-user sessions and per-user API keys.
The webapp now sends `credentials: 'include'` on every request and relies on the `session_id` cookie issued by
`POST /api/auth/login`.

## Deploying to the Media VM

1. Push changes to `main` — GitHub Actions builds and pushes the image
2. On the media VM:
   ```bash
   docker compose pull
   docker compose up -d
   ```
3. The webapp is available at `http://<media-vm-ip>:8402`

## Updating

Pull the latest images and restart:

```bash
docker compose pull webapp journal-server
docker compose up -d
```

ChromaDB data and SQLite data persist in Docker volumes.
