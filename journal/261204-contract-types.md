# Hand-written API types give way to the generated contract types

Issue #43, items F28 and F30: after the contract rollout, the webapp still declared its own copies of several
response types, and three server helpers returned `dict[str, Any]`. Every replacement already existed in
`contract/api.schema.json`, so there is no contract change: `schemas.py`, the schema and `generated/api.ts` are
untouched, and `contract:check` passes.

- Webapp swaps. `api/entities.ts` (`EntityUpdateResponse`), `api/jobs.ts` and `JobHistoryView.vue`
  (`JobListResponse` via `@/types/job`), `api/entries.ts` (`EntryUpdateResponse`, `EntryDeleteResponse`),
  `api/settings.ts` (`RuntimeSettingsUpdateResponse`, `PricingUpdateResponse`), `api/admin.ts` and
  `AdminServerView.vue` (`MoodDimensionsReloadSummary`), `api/preferences.ts` (`PreferencesResponse`),
  `api/storylines.ts` (`StorylineDeleteResponse`), `AdminDashboard.vue` (`AdminUserListResponse`/`AdminUserStats`).
  New re-exports: `types/settings.ts` (mood reload, preferences) and `types/auth.ts` (admin users).
  `LoginView.vue` already used `AuthConfigResponse` after PR #92.
- `updateEntryDate` was typed as `EntryDetail`; the PATCH answers `EntryUpdateResponse`. It is a superset of
  `EntryDetail`, so the store's `currentEntry` assignment is unchanged.
- The type swap surfaced two real mismatches in `vue-tsc`: the mood-reload test mock had no `version`, and the admin
  toggle wrote a boolean into a 0/1 field. The admin list sends `is_active`/`is_admin`/`email_verified`/`is_demo` as
  SQLite integers. The toggle now stores `newState ? 1 : 0` locally; the PATCH body stays a boolean, because the
  server rejects anything else there. The dashboard test asserts both, and failed on the old code.
- F30: `stores/dashboard.ts` lost its `response.meta ?? {...}` fallback (`meta` is required). On the server,
  `_chunk_match_dict`/`_search_result_dict` take `ChunkMatch`/`SearchResult` and return `SearchChunkMatch`/
  `SearchResultItem`, and the mentions route's payload is `list[contract.EntityMention]`. No runtime change.
- `types/entity.ts` dropped the `AliasLookupResponse` and `MergeHistoryResponse` re-exports, unused since #101.
- Not done: `LoginView.vue` still imports `DemoAccountOption` straight from `generated/api` and keeps a
  `demo_accounts ?? []` fallback on a required field. Both are harmless; a later tidy can take them.
