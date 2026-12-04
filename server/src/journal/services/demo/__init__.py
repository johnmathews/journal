"""The demo accounts' nightly maintenance (W16 of the demo-accounts plan).

- :mod:`.snapshot` — export and restore one account's rows and vectors.
- :mod:`.gate` — the per-account "refreshing" switch the auth middleware
  turns into a 503.
- :mod:`.feed` — which diary entries are due, and publishing them.
- :mod:`.maintenance` — the nightly cycle and its daemon thread.
- :mod:`.seeds` — each account's glossary and seed storylines (W17).
- :mod:`.sign_in` — the accounts "Try the demo" on the sign-in page opens.

``docs/demo-accounts.md`` at the repo root describes the whole design.
"""
