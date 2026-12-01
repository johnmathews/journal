-- The demo feed's ledger (W16 of the demo-accounts plan).
--
-- One row per day a demo account has been given its diary entry: which
-- source entry (e.g. "pepys:1665-11-28") went out for which target date, and
-- the entry it became. The nightly maintenance cycle publishes every due
-- target date that has no row here.
--
-- The ledger is part of the account's nightly snapshot, so a restore rolls it
-- back together with the entries: an entry published by a cycle that crashed
-- before its snapshot is published again by the next one.
--
-- No foreign key on entry_id: a visitor may delete the entry during the day,
-- and the restore brings both back.
--
-- Re-runnable: CREATE ... IF NOT EXISTS.

CREATE TABLE IF NOT EXISTS demo_feed_ledger (
    user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    target_date  TEXT    NOT NULL,
    source_key   TEXT    NOT NULL,
    entry_id     INTEGER NOT NULL,
    published_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (user_id, target_date)
);
