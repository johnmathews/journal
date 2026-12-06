"""Each demo account's glossary and seed storylines (W17).

The seeds live in the package, ``journal/demo/seeds/<corpus>/``
(``context/*.md`` and ``storylines.json``; see the README there). The nightly
cycle applies them:

- **Context files are synced every cycle**, so the account always holds
  exactly the seed files: a changed seed reaches the account the night after
  a deploy. Visitors cannot edit them (``demo_policy``).
- **Storylines are created once.** After the entries are published, each seed
  storyline the account lacks (by name) is created on the anchors that
  resolve, and gets one bootstrap job. The storylines are then part of the
  snapshot, so a visitor's change to one is undone by the restore and the
  storyline is never created twice. A seed whose anchors match no entity yet
  is retried the next night.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from importlib.resources import files
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable
    from importlib.resources.abc import Traversable

    from journal.db.context_file_repository import SQLiteContextFileRepository
    from journal.db.storyline_repository import SQLiteStorylineRepository
    from journal.services.jobs import JobRunner

log = logging.getLogger(__name__)


def _default_root() -> Traversable:
    return files("journal.demo") / "seeds"


@dataclass(frozen=True)
class StorylineSeed:
    name: str
    description: str
    anchors: tuple[tuple[str, ...], ...]
    """Anchor slots; each lists candidate entity names, best first."""


def load_context_files(corpus: str, root: Traversable | None = None) -> dict[str, str]:
    """The corpus's context files, by name (the file stem)."""
    folder = (root or _default_root()) / corpus / "context"
    if not folder.is_dir():
        return {}
    return {
        f.name.removesuffix(".md"): f.read_text(encoding="utf-8")
        for f in sorted(folder.iterdir(), key=lambda t: t.name)
        if f.name.endswith(".md")
    }


def load_storylines(corpus: str, root: Traversable | None = None) -> list[StorylineSeed]:
    path = (root or _default_root()) / corpus / "storylines.json"
    if not path.is_file():
        return []
    raw: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return [
        StorylineSeed(
            name=s["name"],
            description=s.get("description", ""),
            anchors=tuple(tuple(slot) for slot in s["anchors"]),
        )
        for s in raw
    ]


def resolve_anchor(
    conn: sqlite3.Connection, user_id: int, candidates: tuple[str, ...]
) -> int | None:
    """The first candidate that names one of the user's entities (by name or
    alias, quarantined entities left out)."""
    for name in candidates:
        key = name.strip().lower()
        row = conn.execute(
            "SELECT e.id FROM entities e WHERE e.user_id = ? AND e.is_quarantined = 0"
            " AND (LOWER(e.canonical_name) = ? OR EXISTS ("
            "   SELECT 1 FROM entity_aliases a"
            "   WHERE a.entity_id = e.id AND a.alias_normalised = ?))"
            " ORDER BY e.id LIMIT 1",
            (user_id, key, key),
        ).fetchone()
        if row is not None:
            return int(row[0])
    return None


class RepoSeeder:
    """Applies the packaged seeds through the repositories and the job runner."""

    def __init__(
        self,
        *,
        connection: Callable[[], sqlite3.Connection],
        context_files: SQLiteContextFileRepository,
        storylines: SQLiteStorylineRepository | None,
        job_runner: JobRunner,
        root: Traversable | None = None,
    ) -> None:
        self._conn = connection
        self._files = context_files
        self._storylines = storylines
        self._jobs = job_runner
        self._root = root

    def sync_context_files(self, user_id: int, corpus: str) -> None:
        want = load_context_files(corpus, self._root)
        have = {f.name: f.content for f in self._files.list_files(user_id)}
        for name in have.keys() - want.keys():
            self._files.delete_file(user_id, name)
        for name, content in want.items():
            if have.get(name) != content:
                self._files.put_file(user_id, name, content)

    def resolve_anchor(self, user_id: int, candidates: tuple[str, ...]) -> int | None:
        """The first candidate that names one of the user's entities."""
        return resolve_anchor(self._conn(), user_id, candidates)

    def ensure_storylines(self, user_id: int, corpus: str) -> int:
        """Create each missing seed storyline; returns how many were created."""
        if self._storylines is None:
            return 0
        existing = {s.name for s in self._storylines.list_storylines(user_id, limit=1000)}
        created = 0
        for seed in load_storylines(corpus, self._root):
            if seed.name in existing:
                continue
            anchors = sorted(
                {
                    eid
                    for slot in seed.anchors
                    if (eid := self.resolve_anchor(user_id, slot)) is not None
                }
            )
            if not anchors:
                log.warning(
                    "Demo seeds: no entity yet for any anchor of %r (user %d); "
                    "trying again next cycle",
                    seed.name,
                    user_id,
                )
                continue
            storyline = self._storylines.create_storyline(
                user_id=user_id,
                entity_ids=anchors,
                name=seed.name,
                description=seed.description,
            )
            created += 1
            try:
                self._jobs.submit_storyline_update(storyline.id, user_id=user_id, bootstrap=True)
            except RuntimeError as exc:
                log.warning(
                    "Demo seeds: created storyline %r but could not queue its bootstrap: %s",
                    seed.name,
                    exc,
                )
            log.info(
                "Demo seeds: user %d gets storyline %r on entities %s",
                user_id,
                seed.name,
                anchors,
            )
        return created
