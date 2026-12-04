# Dependency audits run every week

Issue #22: pip-audit ran only inside `server.yml`, so an advisory stayed unseen until someone opened a server PR,
then blocked that unrelated PR. The monorepo's path filters made the gap wider: a webapp-only week never ran it. The
webapp had no audit step at all.

- New `.github/workflows/audit.yml`: a `server` job runs the same pip-audit command as `server.yml`, and a `webapp`
  job runs `npm audit --audit-level=high`. It runs Mondays at 06:00 UTC, on `workflow_dispatch`, and on PRs that
  change the workflow itself. It builds nothing.
- A failed scheduled run emails the owner, which is the alarm the issue asked for. No auto-filed issue: Dependabot
  alerts (on, with grouped security PRs) already open the fix.
- `server.yml` keeps its blocking pip-audit step, so a server PR still can't merge with a known advisory.
- Shown red before shipping: `pip-audit` on `cryptography==49.0.0` exited 1 (PYSEC-2026-3552), and `npm audit
  --audit-level=high` on a lockfile with `lodash@4.17.15` exited 1. Both audits are clean on `main` today.
- Caveat: GitHub disables schedules in a public repo after 60 days without activity. The workflow's header comment
  says so.
