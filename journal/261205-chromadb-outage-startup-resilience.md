# ChromaDB outage: the server starts without it, and the sign-in page says when the API is down

## What happened (2026-12-05)

- 14:58:56 CET: Proxmox shut the media VM down (`guest-shutdown`, "hypervisor initiated shutdown").
- On boot every container came back except `journal-chromadb`, which had no restart policy.
- `ChromaVectorStore.__init__` raised `Could not connect to a Chroma server`, so `journal-server` crash-looped (438
  restarts). Every `/api/*` request returned 502.
- The webapp was up, so `/login` loaded. `GET /api/auth/config` failed, so the page hid Register and "Try the demo"
  and showed nothing else. The owner noticed the missing demo button, not the outage.
- 22:17 CET: ChromaDB started, `journal-server` restarted to skip Docker's backoff, and `/api/auth/config` returned
  both demo accounts.

## Changes

- **Infra (home-server #553):** `restart: unless-stopped` on `journal-chromadb`, with a test that every compose service
  in the fleet has a restart policy. It was applied on `media` by recreating that one service. `make media` would
  have recreated the whole media stack. The mirror at `server/deploy/docker-compose.prod.yml` is re-synced.
- **Server:** `ChromaVectorStore` still connects at construction. If ChromaDB is down it logs an error and returns,
  and each later call tries to connect again (under a lock, once connected it keeps the collection). With ChromaDB
  down, sign-in and non-search pages work, search and ingestion raise, and `/health` reports `chromadb: error`. The
  demo restore was already safe for a failed vector half: rows restore first and the next restore repairs vectors.
- **Webapp:** when `/api/auth/config` fails, `LoginView` shows "Couldn't reach the server, so you can't sign in
  right now. Reload the page in a few minutes to try again." (`server-unreachable`, `role="alert"`). It uses the page's
  existing error box with the `error-surface`/`error-line`/`error-ink` roles. No new component, so no mockup.

## Considered

A bounded startup retry (wait up to N seconds for ChromaDB, then exit) was the first idea. A lazy connection is
better: a retry still takes the whole API down when ChromaDB is out longer than N, and ChromaDB is needed only for
search and ingestion.
