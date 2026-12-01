-- Demo accounts (W4 of the demo-accounts plan): one login shared by many
-- visitors. Enforcement lives in journal.demo_policy and
-- RequireAuthMiddleware; this column only marks the account.
ALTER TABLE users ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0;

-- A shared login must never carry admin rights. SQLite cannot add a CHECK
-- to an existing table, so two triggers refuse the combination; the
-- database, not a read-then-write in the API, is what guarantees it.
DROP TRIGGER IF EXISTS users_not_admin_and_demo_insert;
CREATE TRIGGER users_not_admin_and_demo_insert
BEFORE INSERT ON users
WHEN NEW.is_admin AND NEW.is_demo
BEGIN
    SELECT RAISE(ABORT, 'admin_and_demo: an account cannot be both admin and demo');
END;

DROP TRIGGER IF EXISTS users_not_admin_and_demo_update;
CREATE TRIGGER users_not_admin_and_demo_update
BEFORE UPDATE OF is_admin, is_demo ON users
WHEN NEW.is_admin AND NEW.is_demo
BEGIN
    SELECT RAISE(ABORT, 'admin_and_demo: an account cannot be both admin and demo');
END;
