# Four named pip-audit exceptions

The dependency audit failed on `main` and on every server PR, which also stops the image build and so every server
deploy. Four new advisories have no fixed release, so upgrading can't clear them:

| Package         | Advisories                                            | Why it is acceptable for now                                   |
| --------------- | ----------------------------------------------------- | -------------------------------------------------------------- |
| `orjson` 3.11.8 | PYSEC-2026-4403, PYSEC-2026-4405, PYSEC-2026-4406     | Only `chromadb-client` uses it, to talk to our own ChromaDB    |
| `pillow` 13.0.0 | CVE-2026-137940                                       | The crash is in `ImageMath`, which neither we nor `pillow_heif` use |

- `server.yml` and `audit.yml` ignore exactly these four IDs. Any other advisory still fails both.
- Checked on the locked versions: exit 1 without the exceptions, exit 0 with them ("7 ignored", because some
  advisories are listed twice).
- The audit won't say when a fix ships, so issue #138 is the reminder to upgrade and delete the exceptions.
