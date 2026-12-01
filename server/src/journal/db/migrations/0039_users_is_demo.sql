-- Demo accounts (W4 of the demo-accounts plan): one login shared by many
-- visitors. Enforcement lives in journal.demo_policy and
-- RequireAuthMiddleware; this column only marks the account.
ALTER TABLE users ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0;
