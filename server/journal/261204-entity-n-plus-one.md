# Entity reads without per-row lookups

Issue #43, item F29. Two entity reads looked something up once per row.

## 1. What was wrong

- `journal_get_entity_relationships` (MCP) loaded an entity's edges, then called `get_entity` for the other end of
  each one. `get_entity` also loads aliases, so each edge cost two statements: 8 statements for one related entity,
  14 for four.
- `GET /api/entities/{id}/mentions` loaded the mentions, then called `QueryService.get_entry` for each mention to get
  its entry date: 4 statements for one mention, 7 for four.

## 2. The fix

- The MCP tool now calls `get_relationship_details_for_entity`, which the REST relationships route already used. It
  joins both entities, so each edge carries `subject_name` and `object_name`. The tool's text output is unchanged;
  new tests in `tests/test_mcp_tools_entities.py` pinned it before the switch and still pass after.
- New `get_mentions_with_dates_for_entity` beside `get_mentions_for_entity` (`entitystore/mentions.py`, and the
  `EntityStore` protocol). It returns `list[tuple[EntityMention, str]]` from one query joining `entries`, with the
  same rows, order and `user_id` scoping as `get_mentions_for_entity`. The mentions route uses it. Returning tuples
  keeps `models.py` free of a one-use dataclass.

The inner joins are safe because every foreign key on `entity_mentions` and `entity_relationships` cascades on
delete (`0004_entities.sql`).

## 3. One behaviour that changed

The old mentions route could return `entry_date: null` when an entry was deleted between its two reads, and a test
pinned that. With one query the race is gone: a mention is returned with its date, or not at all. That test was
replaced by one asserting the route never calls `get_entry`. The contract keeps `entry_date` nullable and its
docstring still describes the old race; changing it would regenerate the contract files, which this unit leaves
alone.

## 4. Verification

- Red before the fix: statement counts 14 vs 8 (MCP) and 7 vs 4 (REST); the `get_entity` spy saw `[1, 2, 3, 4, 4]`
  where only the subject `[1]` should be looked up; the `get_entry` spy saw five calls; the new store method did not
  exist.
- Green after: counts equal for 1 and 4 related rows, no per-row calls, one statement for the new method, and another
  user's mentions are not returned.
