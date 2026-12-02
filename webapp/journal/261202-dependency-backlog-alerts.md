# Dependency backlog: the two webapp alerts and the minor-and-patch group

Part of tracking issue #81 (run `manual-20261202T200308Z`).

## #78, the minor-and-patch group

- Its CI was red, but every test passed. `contract:check` failed: prettier 3.10 writes short union types on one line,
  so the generated `src/types/generated/api.ts` no longer matched. `format:check` would have failed next, on 11 files.
- The fix was a commit on the Dependabot branch: `npm run contract:gen` and `npm run format`. Layout only. In the
  templates the closing `>` of `</pre>` and `</strong>` moves back onto the tag, which adds no rendered whitespace.
- A manual commit stops Dependabot rebasing that PR, so it was merged straight away.

## Alerts #28 and #29

- Both packages are dev-only, so neither reached the nginx image.
- cross-spawn (#28): an in-range bump to 7.1.2, done here rather than through Dependabot's #66 to save a separate
  webapp deploy (the owner's call). #66 was closed as superseded.
- minimatch (#29): after #78, the remaining old copy (10.2.5) came in through `@vue/test-utils` → `js-beautify`, whose
  `editorconfig` and `glob` pin minimatch 10. The fix needs a major, so `package.json` now has an `overrides` block
  for `minimatch` ^11.0.8 and `glob` ^14.0.2. The glob override also clears the glob advisory from #52. When to
  drop them: `webapp/docs/development.md` § Overrides.
- `ws` 8.21.0 under happy-dom showed a new advisory in `npm audit` with no Dependabot alert yet. An in-range bump to
  8.23.1 went into the same PR.
- After the change, `npm audit` reports 0 vulnerabilities and the full suite is green, with coverage unchanged.

## One PR for three changes

Each merge to `main` that touches a part, or its workflow, rebuilds that part's image, and What's Up Docker redeploys
it. To save CI runs, the owner asked for these to land together in #83:

- the alert fixes above (first opened as #82);
- the server minor-and-patch group (Dependabot's #34);
- the five GitHub Actions bumps (#4 to #8), cherry-picked with each pinned SHA checked against its tag.

Breaking changes checked for the Actions majors:

- setup-uv 9 and 10 change cache defaults, but the workflows don't enable the cache.
- setup-python 7 drops `pip-install`, which isn't used.

On the combined branch, the server unit suite passed (3958 tests), and ruff and pip-audit were clean.
