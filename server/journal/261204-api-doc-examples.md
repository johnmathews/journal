# api.md response examples match the contract (#44, W10)

## What was wrong

The JSON response examples in `server/docs/api.md` had drifted from `contract/api.schema.json`. Checked against the
schema, 15 of 79 2xx examples failed. Typical causes: fields added to a `TypedDict` that the example never got
(`date_confirmed` on entries; `is_quarantined`, `quarantine_reason`, `quarantined_at`, `last_seen` on entities;
`status_detail` on jobs; the per-user stats on `/api/admin/users`), fields that were renamed or never existed
(`entity_name` and `canonical_name` instead of `entity`, `bucket_start/end` and `entry_count` instead of
`range_start/end` and `count`, `model_name` and `*_per_mtok` in the pricing table, `mean` and `p90` in the
word-count stats), a wrong enum value (`not_duplicate`, the contract says `rejected`), and the fitness run counters
split in migration 0026.

`GET /health` showed the body of the authenticated `GET /api/health` (with `ingestion` and `queries`), which the
unauthenticated route never returns.

## What changed

- New checker `server/scripts/check_api_doc_examples.py`. It maps each example to its route by the `### METHOD /path`
  heading, finds the route's schema by the `custom_route` name, and validates 2xx examples. It skips request bodies,
  MCP tool examples and `"...": "..."` elisions, and reports non-2xx examples against `ErrorResponse` for
  information. `jsonschema` is not a project dependency; the script runs via `uv run --with jsonschema`.
- The 15 failing examples now pass. `/health` has its own short example (`status`, `checks`); the full example, with
  `ingestion`, `queries` and `fitness`, moved under `GET /api/health`. Stale prose on `GET /api/jobs/{job_id}` (`type`
  was listed as two values) was corrected.
- `docs/api-contract.md` §5 says how to run the checker and that it is not a CI gate yet.

Result: 80 of 80 2xx examples pass (the count went from 79 to 80 because `/api/health` now has a real response
example). Two non-2xx examples (`DELETE /api/entries/{id}` 409 with `job_ids`, `POST /api/entities/{id}/aliases` 409)
carry fields beyond the shared `ErrorResponse`; they are out of scope and left as is.

## Re-run

```bash
cd server && uv run --with jsonschema python scripts/check_api_doc_examples.py --verbose
```

Exit status 1 means at least one 2xx example fails. Making it a CI step is a follow-up.
