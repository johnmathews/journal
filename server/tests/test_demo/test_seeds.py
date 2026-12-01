"""The demo accounts' glossary and seed storylines (W17).

Acceptance (plan W17): the first cycle after the backfill creates the seeded
storylines exactly once and loads the glossary; later cycles do not
duplicate them.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest

from journal.db.context_file_repository import (
    MAX_ACCOUNT_BYTES,
    MAX_FILE_BYTES,
    SQLiteContextFileRepository,
    validate_name,
)
from journal.db.storyline_repository import SQLiteStorylineRepository
from journal.services.demo.seeds import RepoSeeder, load_context_files, load_storylines
from tests.test_demo.test_maintenance import PEPYS, FakeRunner, World

if TYPE_CHECKING:
    from pathlib import Path

    from journal.db.factory import ConnectionFactory


class SeedRunner(FakeRunner):
    def __init__(self, factory: ConnectionFactory) -> None:
        super().__init__(factory)
        self.bootstraps: list[int] = []

    def submit_storyline_update(
        self, storyline_id: int, *, user_id: int, bootstrap: bool = False, **_: Any
    ) -> Any:
        assert bootstrap is True
        self.bootstraps.append(storyline_id)
        return self._job("storyline_update", {"storyline_id": storyline_id}, user_id)


def _seed_root(tmp_path: Path) -> Path:
    root = tmp_path / "seeds"
    ctx = root / "pepys" / "context"
    ctx.mkdir(parents=True)
    (ctx / "people.md").write_text("# People\n\n- my Lord — Sandwich\n")
    (ctx / "places.md").write_text("# Places\n\n- Deptford\n")
    (root / "pepys" / "storylines.json").write_text(
        json.dumps(
            [
                {
                    "name": "Elizabeth and the household",
                    "description": "His wife and the house in Seething Lane.",
                    "anchors": [["Elizabeth Pepys", "my wife"], ["Will Hewer"]],
                },
                {
                    "name": "The Great Fire",
                    "description": "September 1666.",
                    "anchors": [["Great Fire of London"]],
                },
            ]
        )
    )
    return root


def _entity(w: World, name: str, *, alias: str | None = None, quarantined: int = 0) -> int:
    cur = w.conn.execute(
        "INSERT INTO entities (user_id, entity_type, canonical_name, is_quarantined)"
        " VALUES (?, 'person', ?, ?)",
        (PEPYS, name, quarantined),
    )
    eid = int(cur.lastrowid or 0)
    if alias:
        w.conn.execute(
            "INSERT INTO entity_aliases (entity_id, alias_normalised) VALUES (?, ?)",
            (eid, alias),
        )
    w.conn.commit()
    return eid


@pytest.fixture
def world(factory: ConnectionFactory, tmp_path: Path) -> World:
    w = World(factory, tmp_path)
    w.runner = SeedRunner(factory)
    return w


def _seeder(w: World, root: Path) -> RepoSeeder:
    return RepoSeeder(
        connection=w.factory.get,
        context_files=SQLiteContextFileRepository(w.factory),
        storylines=SQLiteStorylineRepository(w.factory),
        job_runner=w.runner,  # type: ignore[arg-type]
        root=root,  # type: ignore[arg-type]
    )


# ── The packaged seeds ────────────────────────────────────────────────


@pytest.mark.parametrize("corpus", ["pepys", "dorothy"])
def test_packaged_seeds_fit_the_context_file_rules(corpus: str) -> None:
    files = load_context_files(corpus)
    assert set(files) >= {"people", "places", "glossary"}
    for name, content in files.items():
        validate_name(name)
        assert len(content.encode()) <= MAX_FILE_BYTES
    assert sum(len(c.encode()) for c in files.values()) <= MAX_ACCOUNT_BYTES


@pytest.mark.parametrize("corpus", ["pepys", "dorothy"])
def test_packaged_storylines_are_well_formed(corpus: str) -> None:
    seeds = load_storylines(corpus)
    assert 3 <= len(seeds) <= 5
    assert len({s.name for s in seeds}) == len(seeds)
    for s in seeds:
        assert s.name.strip() and s.description.strip()
        assert 1 <= len(s.anchors) <= 4
        assert all(slot and all(n.strip() for n in slot) for slot in s.anchors)


# ── Context files ─────────────────────────────────────────────────────


def test_sync_makes_the_account_hold_exactly_the_seed_files(
    world: World, tmp_path: Path
) -> None:
    root = _seed_root(tmp_path)
    repo = SQLiteContextFileRepository(world.factory)
    repo.put_file(PEPYS, "stale", "left over")
    repo.put_file(PEPYS, "people", "old text")

    _seeder(world, root).sync_context_files(PEPYS, "pepys")

    files = {f.name: f.content for f in repo.list_files(PEPYS)}
    assert files == {
        "people": "# People\n\n- my Lord — Sandwich\n",
        "places": "# Places\n\n- Deptford\n",
    }


# ── Storylines ────────────────────────────────────────────────────────


def test_anchors_resolve_by_name_or_alias_and_skip_quarantined(
    world: World, tmp_path: Path
) -> None:
    seeder = _seeder(world, _seed_root(tmp_path))
    _entity(world, "Elizabeth Pepys", quarantined=1)
    wife = _entity(world, "Elizabeth St Michel", alias="my wife")
    hewer = _entity(world, "will hewer")
    assert seeder.resolve_anchor(PEPYS, ("Elizabeth Pepys", "my wife")) == wife
    assert seeder.resolve_anchor(PEPYS, ("Will Hewer",)) == hewer
    assert seeder.resolve_anchor(PEPYS, ("Nobody",)) is None


def test_missing_storylines_are_created_once_with_a_bootstrap(
    world: World, tmp_path: Path
) -> None:
    seeder = _seeder(world, _seed_root(tmp_path))
    wife = _entity(world, "Elizabeth Pepys")
    hewer = _entity(world, "Will Hewer")

    assert seeder.ensure_storylines(PEPYS, "pepys") == 1
    assert seeder.ensure_storylines(PEPYS, "pepys") == 0

    repo = SQLiteStorylineRepository(world.factory)
    [storyline] = repo.list_storylines(PEPYS)
    assert storyline.name == "Elizabeth and the household"
    assert sorted(repo.list_anchors(storyline.id)) == sorted([wife, hewer])
    assert world.runner.bootstraps == [storyline.id]  # type: ignore[attr-defined]


def test_the_cycle_loads_the_glossary_and_creates_storylines_exactly_once(
    world: World, tmp_path: Path
) -> None:
    root = _seed_root(tmp_path)
    _entity(world, "Elizabeth Pepys")
    m = world.maintenance(seeder=_seeder(world, root))
    repo = SQLiteStorylineRepository(world.factory)

    first = m.run_cycle(PEPYS)  # the backfill
    assert first.storylines_created == 1
    [seeded] = repo.list_storylines(PEPYS)

    repo.delete_storyline(seeded.id, PEPYS)  # a visitor deletes it
    second = m.run_cycle(PEPYS)
    third = m.run_cycle(PEPYS)

    assert (second.storylines_created, third.storylines_created) == (0, 0)
    assert [s.id for s in repo.list_storylines(PEPYS)] == [seeded.id]
    assert world.runner.bootstraps == [seeded.id]  # type: ignore[attr-defined]
    names = {f.name for f in SQLiteContextFileRepository(world.factory).list_files(PEPYS)}
    assert names == {"people", "places"}
