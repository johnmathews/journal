# Archive the entry-date-integrity plans and spec

The entry-date-integrity feature shipped on 2026-07-13, but its two plans and its design spec still sat in the active
`docs/` trees, with every checkbox unticked. Issue #26 flagged the webapp plan; the owner's reply to the outside
PR #31 promised to archive all three together.

- Checked each server plan task against the code before closing: the `entry_dates` module, migration 0037
  (`date_confirmed`), `VectorStore.update_entry_metadata`, `find_storyline_ids_for_entry`, the image and voice repair
  gates, and the storyline candidacy filter are all present. The webapp badge and confirm flow are in
  `EntryListView.vue` and `EntryDetailView.vue`.
- Moved the three files into `server/docs/archive/` and `webapp/docs/archive/` with `**Status:** closed 2026-07-13.`
  headers, and added rows to both archive indexes.
- Re-pointed the two live references: `server/docs/entry-date-integrity.md` and the `entry_dates.py` module docstring.
  Dev journal entries keep their original paths as a historical record.
- `webapp/docs/superpowers/` held only this plan, so the folder is gone. `server/docs/superpowers/` still holds other
  plans and specs; whether those are also finished is outside #26.
