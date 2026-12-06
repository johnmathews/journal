# Entity repair no longer cuts names to titles; demo entities rebuilt

**Date:** 2026-12-06

## What was wrong

PR #108 stopped extraction cutting names to "The". An investigation the next morning (read-only: prod DB and the
journal-server logs in Loki) found the same step doing much more damage with titles.

When the AI's `canonical_name` is not in its quote, `_longest_canonical_substring_in_quote` renames the entity to
the longest run of its words that is in the quote. For a 17th-century diary that fires on most names, because the AI
writes modern spellings. Three flaws:

- the quote check was a raw character match, so "Colonel" was "found" in "Colonell";
- among equal runs it took the leftmost, which is usually the title: "Colonel Blunt" became "Colonel", "Lord
  Belasses" became "Lord", "Mr. Hill" became "Mr.";
- the #108 guard only refused runs ending in a function word, so titles, family words and "Of York" passed.

The next lord the AI named was cut to "Lord" too and filed under the same entity by exact name; its aliases then
caught the rest. The sanity sweep could not object: "Lord" is in the quotes. Loki held 612 renames since 7 Nov (5 on
the owner's account, "Back Pain" to "Back"; the rest on the demo accounts). In prod, Pepys had "Lord" (46 mentions,
16 aliases: Sandwich, Ashly, Brouncker, Bellasses, Berkeley, Craven, Coke), "Sir" (24 mentions: Warwick, Penn,
Coventry, Batten, Petty, Viner, Biddulph), "Mr.", "Lady", "Colonel" and about a dozen more, plus fragments like "Of
York" and "At Clerkenwell", and a "Father" that mixed Pepys's father with his father-in-law. It was still happening:
the 03:00 cycle on 6 Dec cut "Colonel Wyndham" to "Colonel".

## The fix

In `services/entity_naming.py`:

- `matches_with_spelling_variants(name, text)`: the same words, consecutive and inside one quotation, allowing a 1–2
  letter tail ("Streete"), doubled letters ("Doggs"), one edit in words of 5+ letters ("Lumbard") and initials ("W.",
  "Ph."). The provider keeps the AI's name when this holds, and the sanity sweep counts it as support.
- `is_too_generic_to_rename_to(name)`: a run the repair may not settle on: it starts with a preposition, ends with a
  function word, or has no word beyond titles, family words, generic nouns, function words and initials.

The repair matches candidates with the spelling-tolerant check, so it is whole-word ("Will" is not in "willing"). Two
old expectations changed: "Coinage and Bullion" against "coynage" now repairs to "Coinage" (right), and "Victory
Over the Dutch" gives "Victory".

Replaying the 289 logged renames that kept their quotes: 55 now keep the AI's name, 124 rename (to Povy, Creed,
Sandwich, Coventry, Hooke and the like; no titles), 110 are flagged for quarantine.

The sanity sweep now also **releases** a quarantine an automatic check set ("canonical_name … not found in …") when a
later quote supports the name. Without it, an entity whose first mention was "my lady" stayed quarantined even after
"my Lady Carteret" turned up; a full re-extraction meets that ordering all the time. A quarantine a person set stays.

## Rebuilding the demo entities

Re-running extraction over the old entities would not clean them: "Lord" and its aliases would pull the new mentions
back. `journal demo rebuild-entities --user-id N --apply` (new; `services/demo/rebuild.py`) deletes every entity of the
account, marks its entries stale, extracts them oldest first, re-anchors the seed storylines by their seed names (so
chapters are kept) and saves a new snapshot. `--resume` continues a cut-off run.

## The April orphans

`PRAGMA foreign_key_check` on prod lists four rows (aliases 499 and 501, merge history 25 and 30, user 1, 17–21
April). `server/journal/260421-entity-search-and-orphan-cleanup.md` records a manual delete of 8 entities that day,
including "Het Groenschap" (alias 501 is "het gonneschap"). A raw sqlite3 connection has foreign keys off, so nothing
cascaded. Every app path uses `get_connection`, which turns them on, so this is not a live bug. The runbook
(`server/docs/production-deployment.md`) now says so beside the DB-query recipe.

## The CLI's author name

The first `rebuild-entities --apply` run (09:38 CET) was stopped after 5 and 8 entries: both diaries got an author
entity called "John". `cli/_services.py::build_services` built the extraction service without a user repository, so
`_get_author_name` fell back to the global `JOURNAL_AUTHOR_NAME`. The server's own wiring (`mcp_server/bootstrap.py`)
already passed it. Fixed with a test (`tests/test_cli_services.py`); the same bug affected `journal extract-entities`.
