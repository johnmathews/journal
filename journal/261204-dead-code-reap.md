# Reap dead code and the unused devDependency (#27)

Issue #27 asked for a sweep with knip/depcheck (webapp) and vulture/deptry (server). Each candidate was grepped on
`main` (4f4583e) before removal: a symbol went only when its sole references were its own definition, its own tests,
or inert mocks. This is a pure refactor; no behaviour changes, so there is no failing test to write first.

## Removed

Webapp:

- devDependency `@tsconfig/node22` (no `tsconfig*.json` extends it).
- `lookupAliasOwner` and `fetchMergeHistory` in `src/api/entities.ts`, with their `vi.fn()` mock entries in
  `EntityDetailView.test.ts` and `EntityListView.test.ts`.
- The `fetchMoodDimensions` / `fetchMoodTrends` re-export in `src/api/insights.ts` (callers import them from
  `@/api/dashboard`), and the two inert mock entries for it in `DashboardView.test.ts`.
- `TileDef` and `TileLayout` in `src/types/tiles.ts` (`TileGrid.vue` declares its own `TileDefLike`); `NamedWidth`
  stays.
- `docs/architecture.md` no longer lists `lookupAliasOwner`.

Server (each with the tests that exercised only it):

- `AuthService.logout_all`, `DemoMaintenance.is_busy`, `IngestionService.replace_transcription`.
- `demo/julian.py` `julian_from_ordinal` (`julian_weekday` stays: `scripts/demo/parse_pepys.py` uses it).
- `storylines/segments.py` `collect_source_entry_ids`, `count_citations`, `is_valid_segment`.
- `SQLiteStorylineRepository.list_storylines_with_anchor`.
- `NullHeadingDetector`.
- `get_activity_detail` on the `StravaProvider` protocol, the stravalib adapter and the three test fakes.
- `count_text_matches` on the `EntryRepository` protocol and the search mixin; `docs/entry-date-integrity.md` updated.
- Freed by #89's merge: `EntityExtractionService._debug`, `models.StorylineChapterState`,
  `notifications.PRIORITY_LOW`.

## Kept, and why

- `JobRunner.submit_reprocess_embeddings`: its four tests are the only tests of the `reprocess_embeddings` worker's
  user scoping (the W1 F15 fix) and its "no ingestion service" path. Removing it would drop that coverage or move the
  tests onto runner internals.
- `EntityStore.record_pair_rejection`: test seeding for the extraction and API tests, like `add_mood_score`;
  production writes go through `_record_pair_rejection_no_commit` when a candidate is dismissed.
- `EntityStore.get_relationships_for_entry`: the read-back the extraction tests use to check what was stored, like
  `get_mood_scores`.
- `DemoRefreshGate.is_closed`: the maintenance tests use it to assert the gate reopens after a cycle.
- `SQLiteUserRepository.delete_preference`: test-only, but open PR #92 edits `db/user_repository.py`; left for later.
- `add_mood_score` / `get_mood_scores`, `providers/ocr.py` `extract_text`, #89's `ExtractionResult.error` and
  `score_entry_or_raise`, the test doubles, `auth_api/*`, and the `public/config.js` / nginx `/config.js` set.
- The server routes behind the two removed webapp functions (`GET /api/entities/aliases/lookup`,
  `GET /api/entities/{id}/merge-history`) stay: they are in the contract and `server/docs/api.md` for API-key
  clients, though no MCP tool or CLI command calls them.

## Follow-ups

- `tests/test_auth_api.py` still assigns a `replace_transcription` stub to a `MagicMock`. It is inert, but the file
  belongs to PR #92, so it was left alone.
- `src/types/entity.ts` still re-exports `AliasLookupResponse` and `MergeHistoryResponse`, which nothing imports
  now. Those generated-type re-exports belong with W8.
