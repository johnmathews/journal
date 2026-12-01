"""The committed demo corpora (plan W15): counts, cleaning and dating.

The JSON files under ``journal/demo/data`` are build outputs of
``server/scripts/demo/build_corpus.py``; these tests pin what the build must
produce so a regenerated corpus cannot silently lose entries, leak editorial
apparatus into the text, or shift a date.
"""

import json
import re
from collections import Counter
from datetime import date
from importlib.resources import files
from typing import Any

import pytest

from journal.demo.julian import julian_to_ordinal, julian_weekday
from journal.demo.mapping import load_dorothy, load_pepys

DATA = files("journal.demo").joinpath("data")

# Leading day ordinal as Wheatley prints it ("2nd.", "Jan. 1st", "21St.").
LEADING_ORDINAL = re.compile(r"^\s*(?:[A-Z][a-z]+\.?\s+)?\d{1,2}\s?(?:st|nd|rd|th|d)\b", re.I)
FORBIDDEN = ("[Footnote", "Project Gutenberg", "Gutenberg", "--[", "[", "]", "ED.]", "--B.")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _raw(name: str) -> dict[str, Any]:
    return json.loads(DATA.joinpath(name).read_text(encoding="utf-8"))


# ---- Pepys --------------------------------------------------------------------

PEPYS_PER_YEAR = {
    1660: 366,
    1661: 356,
    1662: 361,
    1663: 364,
    1664: 365,
    1665: 365,
    1666: 365,
    1667: 365,
    1668: 354,
    1669: 151,
}

# Calendar days 1660-01-01..1669-05-31 with no entry of their own. See
# SOURCES.md ("Pepys: days without an entry") for what each one is.
PEPYS_DAYS_WITHOUT_ENTRY = {
    # inside the multi-day entries "8th, 9th, 10th ... 13th" and "16th ... 19th"
    "1661-07-09", "1661-07-10", "1661-07-11", "1661-07-12", "1661-07-13",
    "1661-07-17", "1661-07-18", "1661-07-19",
    # no heading for these days in the Wheatley text
    "1661-11-26", "1662-03-25", "1662-05-13", "1662-08-16", "1662-11-19",
    "1663-08-30", "1664-09-04", "1668-04-11",
    # pages Pepys left blank (Braybrooke's note at October 1668)
    "1668-09-30", "1668-10-01", "1668-10-02", "1668-10-03", "1668-10-04",
    "1668-10-05", "1668-10-06", "1668-10-07", "1668-10-08", "1668-10-09",
    "1668-10-10",
}  # fmt: skip


def test_pepys_counts() -> None:
    entries = load_pepys()
    assert len(entries) == sum(PEPYS_PER_YEAR.values()) == 3412
    assert Counter(int(e.julian_date[:4]) for e in entries) == PEPYS_PER_YEAR


def test_pepys_dates_are_unique_increasing_and_valid() -> None:
    dates = [e.julian_date for e in load_pepys()]
    assert dates[0] == "1660-01-01"
    assert dates[-1] == "1669-05-31"
    ordinals = [julian_to_ordinal(*map(int, d.split("-"))) for d in dates]
    assert ordinals == sorted(set(ordinals))


def test_pepys_days_without_an_entry_are_exactly_the_documented_ones() -> None:
    start = julian_to_ordinal(1660, 1, 1)
    end = julian_to_ordinal(1669, 5, 31)
    have = {julian_to_ordinal(*map(int, e.julian_date.split("-"))) for e in load_pepys()}
    missing = {o for o in range(start, end + 1) if o not in have}
    documented = {julian_to_ordinal(*map(int, d.split("-"))) for d in PEPYS_DAYS_WITHOUT_ENTRY}
    assert missing == documented


def test_pepys_text_is_clean() -> None:
    for entry in load_pepys():
        for bad in FORBIDDEN:
            assert bad not in entry.text, (entry.julian_date, bad)
        assert not LEADING_ORDINAL.match(entry.text), entry.julian_date
        assert entry.text == entry.text.strip()
        assert "  " not in entry.text
        assert entry.words == len(entry.text.split())
        assert entry.words >= 5


def test_pepys_lords_day_marker_is_kept_in_the_text() -> None:
    entry = next(e for e in load_pepys() if e.julian_date == "1665-01-01")
    assert entry.marker == "Lord’s day"
    assert entry.text.startswith("(Lord’s day). ")


def test_pepys_all_sunday_markers_fall_on_julian_sundays() -> None:
    marked = [e for e in load_pepys() if e.is_sunday_marked]
    assert len(marked) >= 460
    for entry in marked:
        y, m, d = map(int, entry.julian_date.split("-"))
        assert julian_weekday(y, m, d) == 6, entry.julian_date


@pytest.mark.parametrize(
    ("julian", "opening"),
    [
        # Wheatley's typo dates, corrected (the printed ordinal repeats or drops a digit).
        ("1661-11-14", "At the office all the morning. At noon I went"),
        ("1662-05-20", "Sir W. Pen and I did a little business at th"),
        ("1664-12-06", "Up, and in Sir W. Batten’s coach to White Hal"),
        # Printed as " 21St." (a leading space and a capital S); the prototype missed it.
        ("1662-11-21", "Within all day long, helping to put up my hangings"),
    ],
)
def test_pepys_corrected_headings(julian: str, opening: str) -> None:
    entry = next(e for e in load_pepys() if e.julian_date == julian)
    assert entry.text.startswith(opening)


def test_pepys_first_entry_keeps_the_years_preamble() -> None:
    first = load_pepys()[0]
    assert first.text.startswith("Blessed be God, at the end of the last year")
    assert "(Lord’s day). This morning (we living lately in the garret,)" in first.text


def test_pepys_editorial_notes_are_gone_but_supplied_words_stay() -> None:
    first = load_pepys()[0]
    # Block note on Axe Yard removed, sentence rejoined.
    assert "I lived in Axe Yard, having my wife, and servant Jane" in first.text
    # Inline --[note]-- removed.
    assert "and Monk is with his army in Scotland" in first.text
    # A one-word supplied reading keeps its word but loses the brackets.
    assert "it is believed that neither they nor the people" in first.text
    assert "Ed. note" not in first.text


def test_pepys_pound_sign_restored() -> None:
    entry = next(e for e in load_pepys() if e.julian_date == "1660-01-02")
    assert "about the £60 due to my Lord" in entry.text
    assert not any(re.search(r"\bL\d", e.text) for e in load_pepys())


def test_pepys_json_carries_provenance() -> None:
    raw = _raw("pepys.json")
    assert raw["source"]["gutenberg_ebook"] == 4200
    assert re.fullmatch(r"[0-9a-f]{64}", raw["source"]["sha256"])


# ---- Dorothy ------------------------------------------------------------------

DOROTHY_PER_YEAR = {1798: 100, 1800: 137, 1801: 38, 1802: 169, 1803: 2}


def test_dorothy_counts() -> None:
    entries = load_dorothy()
    assert Counter(e.date.year for e in entries) == DOROTHY_PER_YEAR
    assert len(entries) == sum(DOROTHY_PER_YEAR.values()) == 446


def test_dorothy_dates_are_unique_and_increasing() -> None:
    dates = [e.date for e in load_dorothy()]
    assert dates == sorted(set(dates))
    assert dates[0] == date(1798, 1, 20)
    assert dates[-1] == date(1803, 1, 11)


def test_dorothy_excludes_hamburg_and_scotland() -> None:
    dates = [e.date for e in load_dorothy()]
    assert not [d for d in dates if date(1798, 5, 23) <= d <= date(1800, 5, 13)]
    assert not [d for d in dates if d > date(1803, 1, 11)]
    assert {e.section for e in load_dorothy()} == {
        "alfoxden-1798",
        "grasmere-1800",
        "grasmere-1801",
        "grasmere-1802a",
        "grasmere-1802b",
    }


def test_dorothy_text_is_clean() -> None:
    for entry in load_dorothy():
        for bad in (*FORBIDDEN, "_", "Footnote", "ED.", "Illustration"):
            assert bad not in entry.text, (entry.date, bad)
        assert not re.search(r"\[\d+[a-z]?\]", entry.text)
        assert entry.text == entry.text.strip()
        assert entry.words == len(entry.text.split())
        assert any(c.isalpha() for c in entry.text), entry.date  # not just Knight's "..."


def test_dorothy_italic_headings_are_stripped_from_the_body() -> None:
    first = load_dorothy()[0]
    assert first.text.startswith("The green paths down the hill-sides")
    assert first.heading == "Alfoxden, January 20th 1798"
    for entry in load_dorothy():
        if (entry.date_notes or "").startswith("Prose paragraph"):
            continue  # a prose-dated paragraph keeps its opening sentence ("On Thursday ...")
        head = entry.text[:40].lower()
        assert not re.match(rf"^(?:on\s+)?(?:{'|'.join(WEEKDAYS)})\b[,.]", head), entry.date


def test_dorothy_weekday_headings_agree_with_dates_or_are_explained() -> None:
    for entry in load_dorothy():
        named = [i for i, w in enumerate(WEEKDAYS) if w in entry.heading.lower()]
        if named and entry.date.weekday() != named[0]:
            assert entry.date_notes, (entry.date, entry.heading)


@pytest.mark.parametrize(
    ("day", "opening"),
    [
        (date(1802, 7, 9), "On Friday morning, July 9th, William and I set forward"),
        (date(1802, 7, 15), "On Thursday morning, at a little before seven, being the 15th"),
    ],
)
def test_dorothy_july_1802_prose_dated_paragraphs_are_split(day: date, opening: str) -> None:
    entry = next(e for e in load_dorothy() if e.date == day)
    assert entry.text.startswith(opening)
    assert entry.date_notes


def test_dorothy_june_1800_contradictions_follow_the_weekday() -> None:
    by_date = {e.date: e for e in load_dorothy()}
    # "Tuesday 10th" then "Wednesday, 13th June": the weekday is right, the day number is not.
    assert by_date[date(1800, 6, 11)].heading.startswith("Wednesday, 13th June")
    assert by_date[date(1800, 6, 13)].heading.startswith("Friday, 15th June")
    assert "weekday" in (by_date[date(1800, 6, 11)].date_notes or "")


def test_dorothy_dates_table_lists_every_noted_entry() -> None:
    table = DATA.joinpath("DOROTHY-DATES.md").read_text(encoding="utf-8")
    for entry in load_dorothy():
        if entry.date_notes:
            assert f"| {entry.date.isoformat()} |" in table, entry.date


def test_sources_file_records_hashes() -> None:
    sources = DATA.joinpath("SOURCES.md").read_text(encoding="utf-8")
    assert _raw("pepys.json")["source"]["sha256"] in sources
    assert _raw("dorothy.json")["source"]["sha256"] in sources
    assert "4200" in sources
    assert "42856" in sources
