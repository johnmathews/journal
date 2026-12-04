# The webapp image carries OCI revision and source labels

Issue #28: `journal-webapp` was the one published image with no `org.opencontainers.image.revision` or `.source`
label. The home server's deploy notifier could not list what changed in a webapp deploy, and post-deploy checks had
to match image digests by hand.

- `webapp.yml`'s `docker` job now runs `docker/metadata-action` (the same pinned version as `server.yml`) and passes
  its `labels` to `build-push-action`. The title label is `journal-webapp`; revision and source come from the
  action's defaults (`github.sha` and `https://github.com/johnmathews/journal`).
- The tags stay exactly as they were, `:latest` and the full commit SHA, because prod pulls `:latest` and the deploy
  checks look up the SHA tag. The metadata step computes tags too, but the build ignores them.
- Checked after the merge deploys: `docker inspect journal-webapp` on `media` prints the merge commit as its
  revision.
