"""Parse Dorothy Wordsworth's Journals, Vol. I (Gutenberg #42856, Knight 1897) into entries.

A build tool for the demo corpus, not shipped runtime code. Run it through
``build_corpus.py``. The input is untrusted downloaded text: it is only read.

Five of the volume's seven parts are used: Alfoxden (Jan–May 1798) and the
four Grasmere journals (May 1800 – Jan 1803). The Hamburg journal and the
Scottish tour (*Recollections*) are excluded: they are travel writing in a
different form, not day-by-day entries.

An entry starts at a paragraph that opens with an italic date heading
(``_Friday, 16th April_ (_Good Friday_).--``) or at one of the prose-dated
paragraphs listed in :data:`PROSE_DATED`. The heading is removed from the body
(and kept in ``heading`` for audit). Knight's footnotes (``[Footnote N: ...]``,
which can run over several indented paragraphs), inline references (``[N]``),
his bracketed insertions and the ``* * *`` omission rows are removed.

Dates are resolved in order through each section. A heading may give only a
weekday ("_Tuesday._"); it is dated to the next such weekday after the
previous entry, and the build checks that the chain never overruns the next
fully dated heading. Every date that is not a literal reading of its heading
carries a ``date_notes`` reason; contradictions between a heading's weekday and
its day number are decided by hand in :data:`DATE_DECISIONS`.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Final

WEEKDAYS: Final = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS: Final = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)  # fmt: skip

# (label, marker that starts the section in the text, year at its start, included?)
SECTIONS: Final = (
    ("alfoxden-1798", "\n  WRITTEN AT ALFOXDEN\n  FROM 20TH JANUARY", 1798, True),
    ("hamburg-1798", "\n  DAYS SPENT AT HAMBURGH\n", 1798, False),
    ("grasmere-1800", "\n  WRITTEN AT GRASMERE\n  (14TH MAY TO 21ST DECEMBER 1800)", 1800, True),
    ("grasmere-1801", "\n  WRITTEN AT GRASMERE\n  (FROM 10TH OCTOBER 1801", 1801, True),
    ("grasmere-1802a", "\n  WRITTEN AT GRASMERE\n  (FROM 1ST JANUARY 1802", 1802, True),
    ("grasmere-1802b", "\n  WRITTEN AT GRASMERE\n  (9TH JULY 1802", 1802, True),
    ("scotland-1803", "\n  RECOLLECTIONS\n  OF\n  A TOUR MADE IN SCOTLAND", 1803, False),
)
END_MARKER: Final = "\nEND OF VOL. I"

# Paragraphs that start a new day in prose rather than with an italic heading:
# opening words -> (date, reason). The 9 and 15 July 1802 splits are the plan's;
# the others were found by listing every paragraph that opens with "On <day>".
PROSE_DATED: Final = {
    "On _Tuesday_ morning W. and C. set off towards Penrith": (
        "1800-11-18",
        "Prose paragraph opening 'On Tuesday morning', after the Monday 17 November entry;"
        " split into its own entry.",
    ),
    "On Sunday the 17th we went to meet Mary": (
        "1802-01-17",
        "Retrospective prose paragraph dated 'Sunday the 17th' (January, a Sunday);"
        " split from the 3 January entry.",
    ),
    "On Saturday, January 23rd, we left Eusemere": (
        "1802-01-23",
        "Prose paragraph dated 'Saturday, January 23rd' (a Saturday); split into its own entry.",
    ),
    "On Friday morning, July 9th, William and I set forward": (
        "1802-07-09",
        "Prose paragraph dated 'Friday morning, July 9th' (a Friday) that opens the second"
        " 1802 journal; it covers 9-14 July.",
    ),
    "On Thursday morning, at a little before seven, being the 15th July": (
        "1802-07-15",
        "Prose paragraph dated 'Thursday ... the 15th July' (a Thursday); split from 9 July.",
    ),
    "On Thursday morning, 29th, we arrived in London": (
        "1802-07-29",
        "Prose paragraph dated 'Thursday morning, 29th' (July, a Thursday); split from the"
        " 20 July entry. It covers London and Calais to the end of August.",
    ),
    "On Sunday, the 29th of August, we left Calais": (
        "1802-08-29",
        "Prose paragraph dated 'Sunday, the 29th of August' (a Sunday); split into its own entry.",
    ),
    "On Monday, 4th October 1802, my brother William was married": (
        "1802-10-04",
        "Prose paragraph dated 'Monday, 4th October 1802' (a Monday), William's wedding day;"
        " split into its own entry.",
    ),
    "... On Thursday, 30th December, I went to Keswick": (
        "1802-12-30",
        "Prose paragraph dated 'Thursday, 30th December' (1802, a Thursday); split from the"
        " 24 December entry. It runs to Coleridge's leaving on 4 January 1803.",
    ),
}

# Hand decisions for headings whose weekday and day number disagree, and for
# headings the sequential rule would date wrongly. Keyed by (section, heading
# as printed, with italics removed) -> (date, reason); a heading that recurs
# in its section ("Friday Morning") adds the previous entry's date to the key.
DATE_DECISIONS: Final[dict[tuple[str, ...], tuple[str, str]]] = {
    ("alfoxden-1798", "22nd, Thursday"): (
        "1798-05-22",
        "Heading says '22nd, Thursday', but 22 May 1798 was a Tuesday. Knight's footnote 13:"
        " 'If the entry refers to a Thursday, the day of the month should have been written"
        " 24th. Dorothy Wordsworth was not exact as to dates.' Kept on the 22nd: the day"
        " numbers around it are right, and Knight titles the journal 'to 22nd May 1798'.",
    ),
    ("grasmere-1800", "Wednesday, 13th June"): (
        "1800-06-11",
        "Heading says 'Wednesday, 13th June'. Knight's footnote 22: 'This and the two"
        " following dates are incorrectly given. They should be Wednesday 11th, Thursday 12th,"
        " and Friday 13th June.' The weekday follows 'Tuesday 10th'; dated 11 June.",
    ),
    ("grasmere-1800", "Thursday, 14th June"): (
        "1800-06-12",
        "Heading says 'Thursday, 14th June'; Knight's footnote 22 corrects it to Thursday"
        " 12 June, which the weekday confirms.",
    ),
    ("grasmere-1800", "Friday, 15th June"): (
        "1800-06-13",
        "Heading says 'Friday, 15th June'; Knight's footnote 22 corrects it to Friday 13 June,"
        " which the weekday confirms.",
    ),
    ("grasmere-1802a", "Friday Morning", "1802-03-05"): (
        "1802-03-06",
        "Heading says 'Friday Morning', but it follows a full entry for Friday 5 March and"
        " describes a different day (tea at Mrs. Simpson's, not mosses in Easedale). The run"
        " of weekday-only headings after it (its 'Tuesday' is 2 March by Knight's footnote 53)"
        " reaches 'Tuesday, 30th March' only if this is Saturday 6 March: dated 6 March as"
        " Dorothy's slip.",
    ),
    ("grasmere-1802b", "Monday, 31st October"): (
        "1802-11-01",
        "Heading says 'Monday, 31st October', but 31 October 1802 was a Sunday. Knight's"
        " footnote 76: 'This should have been entered 1st November.' Dated Monday 1 November.",
    ),
}

HEAD: Final = re.compile(
    r"^(?:(?P<place>[A-Z][a-z]+),\s*)?_(?P<h>[^_]{1,80})_"
    r"(?P<extra>(?:\s*\[[^\]]*\]|\s*\(_[^)]*_\))*)"
    r"(?P<body>.*)$",
    re.S,
)
ORDINAL: Final = re.compile(r"(\d{1,2})\s*(?:st|nd|rd|th|d)\b")
YEAR: Final = re.compile(r"\b(1[78]\d\d)\b")
SPECIAL: Final = {"new year's day": (1, 1), "christmas day": (12, 25)}
FOOTREF: Final = re.compile(r"\[\d+[a-z]?\]")
OMISSION: Final = re.compile(r"^\s*\*(?:\s+\*)+\s*$")
LEADING_WEEKDAY: Final = re.compile(
    r"^(?:" + "|".join(w.capitalize() for w in WEEKDAYS) + r")\.\s+"
)


@dataclass
class DorothyStats:
    footnotes: int = 0
    footnote_refs: int = 0
    omission_rows: int = 0
    editorial_insertions: int = 0
    illustrations: int = 0
    weekday_only: int = 0
    weekday_checked: int = 0
    dropped_empty: list[str] = field(default_factory=list)


@dataclass
class _Entry:
    date: dt.date
    section: str
    heading: str
    paragraphs: list[str]
    notes: list[str]
    explicit: bool
    """The heading gave a day number (or the date was decided by hand)."""


def _flatten(par: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", ln.strip()) for ln in par.split("\n") if ln.strip()]
    if par.startswith("  ") and len(lines) > 1 and max(len(ln) for ln in lines[:-1]) < 55:
        return "\n".join(lines)  # verse or an inscription
    out = ""
    for ln in lines:
        if not out:
            out = ln
        elif out.endswith("-"):
            out += ln
        else:
            out += " " + ln
    return out


def _is_title(flat: str) -> bool:
    letters = [c for c in flat if c.isalpha()]
    return re.fullmatch(r"[IVX]+", flat) is not None or (
        len(letters) >= 4 and all(c.isupper() for c in letters)
    )


def _clean(text: str, stats: DorothyStats) -> str:
    text, n = FOOTREF.subn("", text)
    stats.footnote_refs += n
    text, n = re.subn(r"\s*\[[^\[\]]*\]", "", text)  # "[They started to walk to Wytheburn.]"
    stats.editorial_insertions += n
    text = text.replace("_", "")  # Gutenberg's italics markers
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +\n", "\n", text)
    return text.strip()


def _heading_info(text: str) -> tuple[int | None, int | None, int | None, int | None, str]:
    """(weekday, month, day, year, lowered) read from a heading."""
    low = text.lower().replace("_", "")
    weekday = next((i for i, w in enumerate(WEEKDAYS) if w in low), None)
    month = next((i + 1 for i, m in enumerate(MONTHS) if m in low), None)
    ordinal = ORDINAL.search(low)
    year = YEAR.search(low)
    return (
        weekday,
        month,
        int(ordinal.group(1)) if ordinal else None,
        int(year.group(1)) if year else None,
        low,
    )


def _resolve(
    head: str, section: str, base_year: int, prev: _Entry | None, stats: DorothyStats
) -> tuple[dt.date | None, str | None, bool]:
    """Date for a heading: (date, note, explicit). ``None`` date: not a date heading."""
    prev_iso = prev.date.isoformat() if prev else ""
    decided = DATE_DECISIONS.get((section, head, prev_iso)) or DATE_DECISIONS.get((section, head))
    if decided is not None:
        return dt.date.fromisoformat(decided[0]), decided[1], True
    weekday, month, day, year, low = _heading_info(head)
    special = next((v for k, v in SPECIAL.items() if k in low), None)
    prev_date = prev.date if prev else None
    if special is not None:
        if year is not None:
            y = year
        elif prev_date is None:
            y = base_year
        else:
            y = prev_date.year + (1 if prev_date.month > special[0] else 0)
        return dt.date(y, *special), None, True
    if day is not None:
        if month is not None:
            months = [month]
        elif prev_date is None:
            raise ValueError(f"{section}: no month for heading {head!r}")
        else:
            # The heading gives no month: the previous entry's month, or a later
            # one if the day number has gone backwards or the weekday says so.
            months = [(prev_date.month + k - 1) % 12 + 1 for k in range(3)]
        for candidate in months:
            y = year or (prev_date.year if prev_date else base_year)
            if prev_date and not year and candidate < prev_date.month:
                y += 1
            try:
                date = dt.date(y, candidate, day)
            except ValueError:
                continue
            if prev_date and date <= prev_date:
                continue
            if weekday is not None and date.weekday() != weekday:
                continue
            break
        else:
            raise ValueError(
                f"{section}: heading {head!r} after {prev_date} fits no date"
                " (a weekday contradiction?); add a DATE_DECISIONS entry"
            )
        if weekday is not None:
            stats.weekday_checked += 1
        note = None
        if month is None and prev_date is not None and date.month != prev_date.month:
            why = "its weekday" if weekday is not None and day > prev_date.day else "the day number"
            note = (
                f"Heading gives no month ({head!r}); {why} places it in"
                f" {MONTHS[date.month - 1].capitalize()}, after the previous entry"
                f" ({prev_date.isoformat()})."
            )
        return date, note, True
    if weekday is not None:
        if prev_date is None:
            raise ValueError(f"{section}: weekday-only heading {head!r} with no previous date")
        stats.weekday_only += 1
        delta = (weekday - prev_date.weekday()) % 7 or 7
        name = WEEKDAYS[weekday].capitalize()
        date = prev_date + dt.timedelta(days=delta)
        note = (
            f"Heading gives only the weekday ({head!r}); dated to the first {name}"
            f" after the previous entry ({prev_date.isoformat()})."
        )
        return date, note, False
    return None, None, False


def parse_dorothy(raw: str) -> tuple[list[dict[str, object]], DorothyStats]:
    raw = raw.lstrip("\ufeff").replace("\r\n", "\n")
    starts = []
    for label, marker, year, include in SECTIONS:
        pos = raw.find(marker)
        if pos < 0:
            raise ValueError(f"section marker not found: {label}")
        starts.append((pos, label, year, include))
    starts.append((raw.index(END_MARKER), "end", 0, False))
    stats = DorothyStats()
    entries: list[_Entry] = []

    for (a, label, year, include), (b, *_rest) in zip(starts, starts[1:], strict=False):
        if not include:
            continue
        current: _Entry | None = None
        in_footnote = False
        footnote_depth = 0
        for par in re.split(r"\n[ \t]*\n", raw[a:b]):
            if not par.strip():
                continue
            indented = par.startswith("  ")
            if par.lstrip().startswith("[Footnote"):
                stats.footnotes += 1
                in_footnote = True
                footnote_depth = par.count("[") - par.count("]")
                continue
            if OMISSION.match(par):
                stats.omission_rows += 1
                in_footnote = False
                continue
            # A footnote runs over the indented paragraphs after it (quoted verse)
            # until its brackets balance or a column-0 paragraph comes.
            if in_footnote:
                if indented and footnote_depth > 0:
                    footnote_depth += par.count("[") - par.count("]")
                    continue
                in_footnote = False
            if par.lstrip().startswith("[Illustration"):
                stats.illustrations += 1
                continue
            flat = _flatten(par)
            if _is_title(flat):
                continue  # section numbers and titles ("V", "DOROTHY WORDSWORTH'S JOURNAL ...")
            prose = next((k for k in PROSE_DATED if flat.startswith(k)), None)
            match = HEAD.match(flat) if prose is None and not indented else None
            date: dt.date | None = None
            note: str | None = None
            explicit = False
            heading = ""
            body = flat
            if prose is not None:
                iso, note = PROSE_DATED[prose]
                date, explicit = dt.date.fromisoformat(iso), True
                heading = prose
            elif match is not None:
                heading = match.group("h").strip().rstrip(".").strip()
                extra = match.group("extra") or ""
                full = (heading + " " + extra.replace("_", "")).strip()
                date, note, explicit = _resolve(
                    heading if _has_decision(label, heading) else full,
                    label,
                    year,
                    current,
                    stats,
                )
                if date is not None:
                    place = match.group("place")
                    heading = (f"{place}, " if place else "") + full.replace("  ", " ")
                    body = match.group("body").lstrip(" .,")
                    body = re.sub(r"^--\s*", "", body)
                    lead = LEADING_WEEKDAY.match(body)
                    if lead:
                        named = WEEKDAYS.index(lead.group(0).strip(" .").lower())
                        if named != date.weekday():
                            raise ValueError(f"{label}: {heading!r}: body names another weekday")
                        body = body[lead.end() :]
            if date is not None:
                if current is not None and date <= current.date:
                    raise ValueError(f"{label}: date went backwards at {heading!r}: {date}")
                current = _Entry(date, label, heading, [body], [note] if note else [], explicit)
                entries.append(current)
                continue
            if current is None:
                continue  # section titles before the first entry
            current.paragraphs.append(flat)

    _check_weekday_chains(entries)
    out: list[dict[str, object]] = []
    for e in entries:
        text = _clean("\n\n".join(p for p in e.paragraphs if p), stats)
        if not any(c.isalpha() for c in text):
            # Knight printed the heading and an ellipsis only ("_19th._-- ..."): there is
            # nothing of Dorothy's to publish.
            stats.dropped_empty.append(f"{e.date.isoformat()} ({e.heading}): {text!r}")
            continue
        record: dict[str, object] = {
            "date": e.date.isoformat(),
            "section": e.section,
            "heading": " ".join(FOOTREF.sub("", e.heading).replace("_", "").split()),
        }
        if e.notes:
            record["date_notes"] = " ".join(e.notes)
        record["words"] = len(text.split())
        record["text"] = text
        out.append(record)
    return out, stats


def _has_decision(section: str, heading: str) -> bool:
    return any(k[:2] == (section, heading) for k in DATE_DECISIONS)


def _check_weekday_chains(entries: list[_Entry]) -> None:
    """A run of weekday-only headings must end before the next fully dated entry."""
    for i, entry in enumerate(entries):
        if entry.explicit:
            continue
        nxt = next((e for e in entries[i + 1 :] if e.explicit and e.section == entry.section), None)
        if nxt is not None and entry.date >= nxt.date:
            raise ValueError(
                f"weekday-only heading {entry.heading!r} dated {entry.date} overruns the next"
                f" dated heading {nxt.heading!r} ({nxt.date}); add a DATE_DECISIONS entry"
            )
