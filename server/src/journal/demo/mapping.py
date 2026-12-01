"""Which diary entry belongs on which day of the demo accounts.

Two rules, decided in the demo-accounts plan:

* **D4, Pepys: a weekday-preserving shift.** An entry dated in the Julian
  calendar is published on the same physical day moved forward by
  :data:`PEPYS_SHIFT_DAYS` (131,845 days, exactly 18,835 weeks). Julian
  1665-01-01, a Sunday, lands on Sunday 2026-01-04, so Pepys's Sundays stay
  Sundays and 2026 plays the plague year. The diary runs out on 2030-06-03.
* **D5, Dorothy Wordsworth: a season-true per-day union.** For a target day
  the candidates are her entries for that month and day from any source year
  (1798, 1800, 1801, 1802, 1803), oldest first; the target year picks one by
  rotation, ``candidates[target.year % len(candidates)]``, so consecutive
  years show different entries where several exist. 29 February has no
  source entry.

The corpora are read once from the package's ``data/`` directory.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from functools import cache
from importlib.resources import files
from typing import Any, Final

from journal.demo.julian import julian_to_ordinal, parse_julian_iso

PEPYS_SHIFT_DAYS: Final = 131_845
"""Days added to a Pepys entry's Gregorian-equivalent date (18,835 weeks)."""

# Lord's day (also "Lord’s-day"), Sunday, Whitsunday, Whit-sunday, Easter day.
_SUNDAY_MARKER: Final = re.compile(r"lord[’']s[\s-]day|sunday|easter", re.I)


@dataclass(frozen=True, slots=True)
class PepysEntry:
    """One diary entry of Samuel Pepys."""

    julian_date: str
    """The date Pepys wrote, ``YYYY-MM-DD`` in the Julian calendar."""
    text: str
    """The cleaned entry, starting after Wheatley's day ordinal."""
    words: int
    marker: str | None = None
    """The heading's parenthetical, e.g. ``"Lord’s day"`` or ``"Office day"``."""
    through: str | None = None
    """Last Julian date of a multi-day entry ("16th, 17th, 18th, 19th.")."""

    @property
    def target_date(self) -> date:
        return pepys_target_date(self.julian_date)

    @property
    def is_sunday_marked(self) -> bool:
        """The heading calls the day a Sunday (Lord's day, Whitsunday, Easter day...)."""
        return self.marker is not None and _SUNDAY_MARKER.search(self.marker) is not None

    @property
    def source_key(self) -> str:
        return f"pepys:{self.julian_date}"


@dataclass(frozen=True, slots=True)
class DorothyEntry:
    """One journal entry of Dorothy Wordsworth."""

    date: date
    """The date she wrote about (Gregorian; hand-checked, see DOROTHY-DATES.md)."""
    section: str
    """Which journal it comes from, e.g. ``"grasmere-1802a"``."""
    heading: str
    """Her date heading as printed, kept for audit; not part of :attr:`text`."""
    text: str
    words: int
    date_notes: str | None = None
    """Why the date differs from a literal reading of the heading, if it does."""

    @property
    def source_key(self) -> str:
        return f"dorothy:{self.date.isoformat()}"


def pepys_target_date(julian_date: str) -> date:
    """The demo date on which the Pepys entry dated ``julian_date`` is published."""
    return date.fromordinal(julian_to_ordinal(*parse_julian_iso(julian_date)) + PEPYS_SHIFT_DAYS)


def _read_json(name: str) -> dict[str, Any]:
    resource = files("journal.demo").joinpath("data").joinpath(name)
    return json.loads(resource.read_text(encoding="utf-8"))


@cache
def load_pepys() -> tuple[PepysEntry, ...]:
    """Every Pepys entry, in date order."""
    raw = _read_json("pepys.json")
    return tuple(
        PepysEntry(
            julian_date=e["date_julian"],
            text=e["text"],
            words=e["words"],
            marker=e.get("marker"),
            through=e.get("through_julian"),
        )
        for e in raw["entries"]
    )


@cache
def load_dorothy() -> tuple[DorothyEntry, ...]:
    """Every Dorothy Wordsworth entry, in date order."""
    raw = _read_json("dorothy.json")
    return tuple(
        DorothyEntry(
            date=date.fromisoformat(e["date"]),
            section=e["section"],
            heading=e["heading"],
            text=e["text"],
            words=e["words"],
            date_notes=e.get("date_notes"),
        )
        for e in raw["entries"]
    )


@cache
def _pepys_by_target() -> dict[date, PepysEntry]:
    return {e.target_date: e for e in load_pepys()}


@cache
def _dorothy_by_month_day() -> dict[tuple[int, int], tuple[DorothyEntry, ...]]:
    grouped: dict[tuple[int, int], list[DorothyEntry]] = defaultdict(list)
    for entry in load_dorothy():
        grouped[(entry.date.month, entry.date.day)].append(entry)
    return {k: tuple(sorted(v, key=lambda e: e.date)) for k, v in grouped.items()}


def pepys_entry_for(target: date) -> PepysEntry | None:
    """The Pepys entry published on ``target``, or ``None`` if that day has none.

    Days covered only by the tail of a multi-day entry, days Pepys has no entry
    for, and every day outside 1660-01-01..1669-05-31 (shifted) return ``None``.
    """
    return _pepys_by_target().get(target)


def dorothy_candidates(month: int, day: int) -> tuple[DorothyEntry, ...]:
    """Dorothy's entries for this month and day in any source year, oldest first."""
    return _dorothy_by_month_day().get((month, day), ())


def dorothy_entry_for(target: date) -> DorothyEntry | None:
    """The Dorothy Wordsworth entry published on ``target`` (D5), or ``None``."""
    candidates = dorothy_candidates(target.month, target.day)
    if not candidates:
        return None
    return candidates[target.year % len(candidates)]


__all__ = [
    "PEPYS_SHIFT_DAYS",
    "DorothyEntry",
    "PepysEntry",
    "dorothy_candidates",
    "dorothy_entry_for",
    "load_dorothy",
    "load_pepys",
    "pepys_entry_for",
    "pepys_target_date",
]
