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
- cross-spawn (#28): an in-range bump to 7.1.2. Folded into this PR, and Dependabot's #66 closed as superseded, to
  save a separate webapp deploy (the owner's call).
- minimatch (#29): after #78, the remaining old copy (10.2.5) came in through `@vue/test-utils` → `js-beautify`, whose
  `editorconfig` and `glob` pin minimatch 10. The fix needs a major, so `package.json` now has an `overrides` block
  for `minimatch` ^11.0.8 and `glob` ^14.0.2. The glob override also clears the glob advisory from #52. When to
  drop them: `webapp/docs/development.md` § Overrides.
- `ws` 8.21.0 under happy-dom showed a new advisory in `npm audit` with no Dependabot alert yet. An in-range bump to
  8.23.1 went into the same PR.
- After the change, `npm audit` reports 0 vulnerabilities and the full suite is green, with coverage unchanged.
