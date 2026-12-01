-- Per-user context files (W8 of the demo-accounts plan).
--
-- A context file is a short markdown list (people, places, a glossary) that
-- primes OCR and transcription with the spellings an account's journal uses.
-- They used to be one directory for the whole server (OCR_CONTEXT_DIR); each
-- account now has its own, so a stranger is never primed with another
-- account's names. The size caps (32 KB a file, 100 KB an account) are
-- enforced in journal.db.context_file_repository.
--
-- Re-runnable: CREATE ... IF NOT EXISTS.

CREATE TABLE IF NOT EXISTS user_context_files (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name       TEXT    NOT NULL,
    content    TEXT    NOT NULL,
    updated_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (user_id, name)
);
