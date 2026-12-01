"""Date mapping for the demo diaries (plan W15, decisions D4 and D5).

D4: a Pepys entry dated in the Julian calendar is published on its
Gregorian-equivalent date shifted by 131,845 days (18,835 weeks), so the
weekday is kept: Julian 1665-01-01 (a Sunday) lands on 2026-01-04 (a Sunday).

D5: Dorothy Wordsworth is replayed season-true: for a target day, the
candidates are her entries for that month and day in any source year, and
the target year picks one by rotation.
"""

from datetime import date, timedelta

import pytest

from journal.demo.julian import (
    julian_from_ordinal,
    julian_to_ordinal,
    julian_weekday,
)
from journal.demo.mapping import (
    PEPYS_SHIFT_DAYS,
    DorothyEntry,
    PepysEntry,
    dorothy_candidates,
    dorothy_entry_for,
    load_dorothy,
    load_pepys,
    pepys_entry_for,
    pepys_target_date,
)

SUNDAY = 6  # date.weekday() convention, Monday = 0


# ---- Julian calendar arithmetic ---------------------------------------------


@pytest.mark.parametrize(
    ("julian", "gregorian"),
    [
        # Rome's switch: Thursday 4 October 1582 (Julian) was followed by
        # Friday 15 October 1582 (Gregorian).
        ((1582, 10, 4), date(1582, 10, 14)),
        ((1582, 10, 5), date(1582, 10, 15)),
        # Britain's switch: Wednesday 2 September 1752 was followed by
        # Thursday 14 September 1752.
        ((1752, 9, 2), date(1752, 9, 13)),
        ((1752, 9, 3), date(1752, 9, 14)),
        # Pepys's century: ten days apart.
        ((1665, 1, 1), date(1665, 1, 11)),
        ((1666, 9, 2), date(1666, 9, 12)),
        # 1700 is a Julian leap year but not a Gregorian one; the gap grows to 11.
        ((1700, 2, 28), date(1700, 3, 10)),
        ((1700, 2, 29), date(1700, 3, 11)),
        ((1700, 3, 1), date(1700, 3, 12)),
        ((2000, 1, 1), date(2000, 1, 14)),
    ],
)
def test_julian_to_ordinal_known_dates(julian: tuple[int, int, int], gregorian: date) -> None:
    assert julian_to_ordinal(*julian) == gregorian.toordinal()


def test_julian_weekdays_match_the_record() -> None:
    assert julian_weekday(1582, 10, 4) == 3  # Thursday
    assert julian_weekday(1752, 9, 2) == 2  # Wednesday
    assert julian_weekday(1665, 1, 1) == SUNDAY
    assert julian_weekday(1666, 9, 2) == SUNDAY  # the Great Fire began on a Sunday


@pytest.mark.parametrize(
    "bad",
    [(1661, 2, 29), (1665, 4, 31), (1665, 13, 1), (1665, 0, 1), (1665, 1, 0), (1665, 1, 32)],
)
def test_invalid_julian_dates_raise(bad: tuple[int, int, int]) -> None:
    with pytest.raises(ValueError):
        julian_to_ordinal(*bad)


def test_julian_round_trip_over_pepys_century() -> None:
    start = julian_to_ordinal(1600, 1, 1)
    end = julian_to_ordinal(1700, 12, 31)
    previous: tuple[int, int, int] | None = None
    for ordinal in range(start, end + 1):
        ymd = julian_from_ordinal(ordinal)
        assert julian_to_ordinal(*ymd) == ordinal
        if previous is not None:
            assert ymd > previous
        previous = ymd
    # 101 Julian years, 26 of them leap (1600, 1604, ..., 1700).
    assert end - start + 1 == 101 * 365 + 26


# ---- Pepys (D4) ---------------------------------------------------------------


def test_pepys_shift_is_whole_weeks() -> None:
    assert PEPYS_SHIFT_DAYS == 131_845
    assert PEPYS_SHIFT_DAYS % 7 == 0


def test_pepys_anchor_lands_sunday_on_sunday() -> None:
    target = pepys_target_date("1665-01-01")
    assert target == date(2026, 1, 4)
    assert target.weekday() == SUNDAY


def test_today_maps_to_pepys_1665_11_28() -> None:
    entry = pepys_entry_for(date(2026, 12, 1))
    assert entry is not None
    assert entry.julian_date == "1665-11-28"
    assert entry.target_date == date(2026, 12, 1)


def test_great_fire_lands_on_sunday_2027_09_05() -> None:
    assert pepys_target_date("1666-09-02") == date(2027, 9, 5)
    entry = pepys_entry_for(date(2027, 9, 5))
    assert entry is not None
    assert entry.julian_date == "1666-09-02"
    assert "fire" in entry.text.lower()


def test_every_sunday_marked_pepys_entry_maps_to_a_sunday() -> None:
    marked = [e for e in load_pepys() if e.is_sunday_marked]
    assert len(marked) >= 460
    wrong = [e.julian_date for e in marked if e.target_date.weekday() != SUNDAY]
    assert wrong == []


def test_every_pepys_weekday_marker_matches_its_target_weekday() -> None:
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    checked = 0
    for entry in load_pepys():
        if entry.marker is None:
            continue
        for index, name in enumerate(names):
            if name.lower() in entry.marker.lower() and "whit" not in entry.marker.lower():
                checked += 1
                assert entry.target_date.weekday() == index, entry.julian_date
    assert checked > 10


def test_pepys_range_and_ends() -> None:
    entries = load_pepys()
    assert entries[0].target_date == pepys_target_date("1660-01-01")
    assert entries[-1].julian_date == "1669-05-31"
    assert entries[-1].target_date == date(2030, 6, 3)  # F8: the diary runs out here
    assert pepys_entry_for(date(2030, 6, 4)) is None
    assert pepys_entry_for(entries[0].target_date - timedelta(days=1)) is None


def test_pepys_entry_for_is_the_inverse_of_target_date() -> None:
    for entry in load_pepys()[::37]:
        assert pepys_entry_for(entry.target_date) == entry


def test_pepys_multi_day_entry_maps_only_to_its_first_day() -> None:
    # "8th, 9th, 10th, 11th, 12th, 13th." is one entry in July 1661.
    first = pepys_entry_for(pepys_target_date("1661-07-08"))
    assert first is not None
    assert first.through == "1661-07-13"
    assert pepys_entry_for(pepys_target_date("1661-07-09")) is None


def test_pepys_source_key() -> None:
    entry = pepys_entry_for(date(2026, 12, 1))
    assert entry is not None
    assert entry.source_key == "pepys:1665-11-28"


def test_loaders_are_cached() -> None:
    assert load_pepys() is load_pepys()
    assert load_dorothy() is load_dorothy()
    assert isinstance(load_pepys()[0], PepysEntry)
    assert isinstance(load_dorothy()[0], DorothyEntry)


# ---- Dorothy (D5) ----------------------------------------------------------------


def _year_days(year: int) -> list[date]:
    day = date(year, 1, 1)
    out = []
    while day.year == year:
        out.append(day)
        day += timedelta(days=1)
    return out


def test_dorothy_fills_at_least_290_days_of_a_leap_year() -> None:
    # 290 of 366. The plan's 291 came from the Phase 1 prototype, which dated the June
    # 1800 weekday-only run a week late (26 June - 2 July instead of 14-25 June; Knight's
    # footnote 22) and kept 1798-04-19, which Knight printed as "..." only. Splitting the
    # prose-dated paragraphs (9 and 15 July, 30 December) and Knight's footnote 76
    # (1 November 1802) won days back. Pinned so a rebuild that changes it is noticed.
    filled = [d for d in _year_days(2028) if dorothy_entry_for(d) is not None]
    assert len(_year_days(2028)) == 366
    assert len(filled) >= 290
    assert len(filled) == 290


def test_dorothy_has_no_february_29() -> None:
    assert dorothy_entry_for(date(2028, 2, 29)) is None


def test_dorothy_entry_matches_target_month_and_day() -> None:
    for day in _year_days(2027):
        entry = dorothy_entry_for(day)
        if entry is not None:
            assert (entry.date.month, entry.date.day) == (day.month, day.day)


def test_dorothy_rotation_picks_by_target_year() -> None:
    # Find a month-day with several candidates and check the rotation rule.
    multi = [d for d in _year_days(2027) if len(dorothy_candidates(d.month, d.day)) >= 2]
    assert len(multi) > 50
    for day in multi:
        candidates = dorothy_candidates(day.month, day.day)
        assert [c.date for c in candidates] == sorted(c.date for c in candidates)
        for year in (2026, 2027, 2028):
            expected = candidates[year % len(candidates)]
            assert dorothy_entry_for(day.replace(year=year)) == expected
        # Consecutive years show different entries where several exist.
        assert dorothy_entry_for(day.replace(year=2026)) != dorothy_entry_for(
            day.replace(year=2027)
        )


def test_dorothy_july_1802_prose_splits_are_reachable() -> None:
    candidates = dorothy_candidates(7, 15)
    assert date(1802, 7, 15) in [c.date for c in candidates]


def test_dorothy_source_key() -> None:
    entry = dorothy_candidates(7, 9)[-1]
    assert entry.source_key == f"dorothy:{entry.date.isoformat()}"
