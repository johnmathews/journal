"""Parse the Diary of Samuel Pepys (Project Gutenberg #4200, Wheatley's edition) into dated entries.

A build tool for the demo corpus, not shipped runtime code. Run it through
``build_corpus.py``. The input is untrusted downloaded text: it is only read.

The diary is split into paragraphs (blank-line separated). Within a month
(``JANUARY 1659-1660`` style headings) an entry starts at a column-0 paragraph
whose first token is a day ordinal ("2nd.", "Jan. 1st (Lord’s day).",
"8th, 9th, 10th ... 13th.") and whose day follows the previous one. Wheatley's
and Braybrooke's notes are removed:

* indented paragraphs starting with ``[`` (block notes), with every indented
  paragraph after them up to the next column-0 paragraph,
* indented quotations that are the editors' illustrations
  (:data:`EDITORIAL_INDENTED`) and the Gutenberg editor's yearly "bookmarks",
* whole column-0 paragraphs in brackets (``[Ed. note: ...]``),
* inline ``--[...]--`` notes,
* inline ``[...]`` of more than three words, or a capitalised clarification
  right after a name or pronoun (``he [Monk]``, ``Houseman’s [Huysman]``).

A short bracket that supplies a missing word (``[not]``, ``[Sir] W. Pen``,
``F[l]eet``) keeps its word and loses the brackets, because dropping it can
invert the sentence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

from journal.demo.julian import julian_month_days, julian_weekday

MONTHS: Final = (
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
)  # fmt: skip
MONTH_HEAD: Final = re.compile(r"^(" + "|".join(MONTHS) + r")\s+(\d{4})(?:-(\d{2,4}))?$")
_ABBR: Final = {m[:3].lower(): i + 1 for i, m in enumerate(MONTHS)}
_WEEKDAYS: Final = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_ORD: Final = r"(?:\d{1,2}\s?(?:st|nd|rd|th|d)|Loth)"
HEADING: Final = re.compile(
    r"^ ?(?:(?P<mon>Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec|"
    r"January|February|March|April|August|September|October|November|December)\.?\s+)?"
    r"(?P<day>\d{1,2})\s?(?:st|nd|rd|th|d)\b"
    rf"(?P<more>(?:\s*(?:,|and|to|-)\s*{_ORD}\b)*)"
    r"(?P<year>,\s*16\d\d)?"
    r"(?P<rest>.*)$",
    re.S | re.I,
)
# What may follow the ordinal(s) in a real heading.
_HEADING_TAIL: Final = re.compile(r"^(?:[.,:;]|\s*\(|\s+(?=[A-Z]))")
_MARKER: Final = re.compile(r"^\(([^()]{1,60})\)|^(Office day|Lord’s day|Sunday)(?=[.;,:])")

# Wheatley's misprinted day ordinals, checked by hand against the sequence
# and the weekday markers around them: (year, month, printed day, opening) -> day.
TYPO_DAYS: Final = {
    (1661, 11, 4, "At the office all the morning. At noon I went"): 14,
    (1662, 5, 10, "Sir W. Pen and I did a little business at th"): 20,
    (1664, 12, 5, "Up, and in Sir W. Batten’s coach to White Hal"): 6,
}

INLINE_NOTE: Final = re.compile(r"\s*--\[.*?\]--\s*", re.S)
BRACKET: Final = re.compile(r"\[([^\[\]]*)\]")
_PRONOUNS: Final = frozenset({"he", "she", "him", "her", "his", "they", "them", "it", "who", "we"})
_EDITORIAL: Final = re.compile(r"Ed\.|i\.\s?e\.|\bsic\b|\?|\d")

# Indented quotations with no bracket that are Braybrooke's or Wheatley's
# illustrations, not Pepys's text (found by reviewing every indented paragraph
# the parser keeps; Pepys's own copied letters, recipes and verses stay).
EDITORIAL_INDENTED: Final = (
    "“Jan. 20th. Then there went out of the City",  # Rugge's Diurnal
    "“Jan. 21st. Because the Speaker was sick",  # Rugge's Diurnal
    "“Monk under a hood",  # Rugge's Diurnal
    "“Branle. Espece de danse",  # Dictionnaire de l'Académie
    "“My grave Lord Keeper led the brawls",  # Gray, A Long Story
)


@dataclass
class PepysStats:
    block_notes: int = 0
    column0_notes: int = 0
    inline_notes: int = 0
    editorial_brackets_dropped: int = 0
    supplied_words_kept: int = 0
    typo_dates_corrected: int = 0
    unbalanced_notes_closed: int = 0
    bookmark_lists: int = 0
    editorial_quotes: int = 0
    anomalies: list[str] = field(default_factory=list)


@dataclass
class _Entry:
    year: int
    month: int
    day: int
    through: int | None
    marker: str | None
    paragraphs: list[str]
    notes: list[str]


def _is_indented(par: str) -> bool:
    # Two or more spaces: one leading space is a typo in column-0 text (" 21St.").
    return par.startswith("  ")


def _keeps_line_breaks(lines: list[str]) -> bool:
    """Indented verse or a table: dot-leader rows, or every line but the last is short.

    Hard-wrapped prose fills its lines to about 70 characters."""
    if any("...." in ln for ln in lines):
        return True
    return max(len(ln) for ln in lines[:-1]) < 55


def _flatten(par: str) -> str:
    """Join a hard-wrapped paragraph into one line; keep indented verse lines apart."""
    lines = [re.sub(r"[ \t]+", " ", ln.strip()) for ln in par.split("\n") if ln.strip()]
    if _is_indented(par) and len(lines) > 1 and _keeps_line_breaks(lines):
        return "\n".join(lines)
    out = ""
    for ln in lines:
        if not out:
            out = ln
        elif out.endswith("-"):
            out += ln  # "sword-" + "bearer", or an em-dash "--" at the line end
        else:
            out += " " + ln
    return out


def _bracket_replacement(match: re.Match[str], stats: PepysStats) -> str:
    inner = match.group(1).strip()
    before = match.string[: match.start()].rstrip()
    prev_word = before.split()[-1] if before.split() else ""
    words = inner.split()
    clarification = (
        inner[:1].isupper()
        and inner not in {"Sir", "Lord", "Lady", "Mr.", "Mrs.", "Dr.", "King", "Queen", "Duke"}
        and (prev_word[:1].isupper() or prev_word.lower().strip(",;") in _PRONOUNS)
    )
    if not words or len(words) > 3 or _EDITORIAL.search(inner) or clarification:
        stats.editorial_brackets_dropped += 1
        return ""
    stats.supplied_words_kept += 1
    return inner


def clean_text(text: str, stats: PepysStats) -> str:
    text, n = INLINE_NOTE.subn(" ", text)
    stats.inline_notes += n
    # Innermost first, so a bracket inside a bracket is handled before its parent.
    while BRACKET.search(text):
        text = BRACKET.sub(lambda m: _bracket_replacement(m, stats), text)
    text = re.sub(r"\bL(\d)", r"£\1", text)  # Gutenberg's ASCII "L60" for £60
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +\n", "\n", text)
    text = re.sub(r"\s+([,;:])", r"\1", text)
    text = re.sub(r"\s+\.(?!\.)", ".", text)
    text = re.sub(r"\(\s+", "(", text)
    return text.strip()


def _join_paragraphs(pars: list[str]) -> str:
    """Rejoin a sentence that a removed block note had split into two paragraphs."""
    out: list[str] = []
    for par in pars:
        if out and (par[:1].islower() or par[:1] in ",;:)" or out[-1].endswith((",", "--"))):
            sep = "" if out[-1].endswith("--") else " "
            out[-1] = out[-1] + sep + par
        else:
            out.append(par)
    return "\n\n".join(out)


def _heading_body(rest: str) -> tuple[str, str | None]:
    """Strip the separator after the ordinal; return (body, marker)."""
    body = rest.lstrip(" .,:;")
    body = body.replace("(Lord’s day’)", "(Lord’s day)")
    marker_match = _MARKER.match(body)
    marker = None
    if marker_match:
        marker = (marker_match.group(1) or marker_match.group(2)).strip().rstrip(".")
    return body, marker


def parse_pepys(raw: str) -> tuple[list[dict[str, object]], PepysStats]:
    """Return (entries, stats). ``raw`` is the whole Gutenberg file."""
    raw = raw.lstrip("\ufeff").replace("\r\n", "\n")
    start = raw.index("\nJANUARY 1659-1660\n")
    end = raw.index("\nEND OF THE DIARY.")
    paragraphs = re.split(r"\n[ \t]*\n", raw[start:end])
    stats = PepysStats()
    entries: list[_Entry] = []
    preamble: list[str] = []
    year = month = 0
    last_day = 0
    current: _Entry | None = None
    note_depth = 0
    in_note = False
    in_bookmarks = False

    for par in paragraphs:
        if not par.strip():
            continue
        indented = _is_indented(par)
        # The Gutenberg editor appended a list of quotable lines ("ETEXT EDITOR’S
        # BOOKMARKS") after each year's last entry; it is indented and runs until
        # the next column-0 paragraph (the next month heading).
        if par.lstrip().startswith("ETEXT EDITOR"):
            stats.bookmark_lists += 1
            in_bookmarks = True
            continue
        if in_bookmarks:
            if indented:
                continue
            in_bookmarks = False
        # A block note is indented and starts with "[". It runs over every indented
        # paragraph that follows it, up to the next column-0 paragraph: Wheatley's
        # brackets do not always balance ("[‘Exit tyrannus ... xxx.)", "Mansell]"),
        # so bracket depth alone would leak note text into the diary or swallow
        # the diary into a note.
        if in_note:
            if indented:
                note_depth += par.count("[") - par.count("]")
                continue
            if note_depth != 0:
                stats.unbalanced_notes_closed += 1
            in_note = False
        if indented and par.lstrip().startswith("["):
            stats.block_notes += 1
            in_note = True
            note_depth = par.count("[") - par.count("]")
            continue
        flat = _flatten(par)
        if indented and flat.startswith(EDITORIAL_INDENTED):
            stats.editorial_quotes += 1
            continue
        if flat.startswith("[") and flat.endswith("]") and flat.count("[") == flat.count("]"):
            stats.column0_notes += 1
            continue
        head = MONTH_HEAD.match(flat)
        if head:
            month = MONTHS.index(head.group(1)) + 1
            y1, y2 = head.group(2), head.group(3)
            # '1659-1660' / '1660-61': Pepys began his year on 1 January.
            year = int(y2) if y2 and len(y2) == 4 else int(y1[:2] + y2) if y2 else int(y1)
            last_day = 0
            continue
        m = HEADING.match(flat) if not indented else None
        if m and month and _HEADING_TAIL.match(m.group("rest") or "."):
            day = int(m.group("day"))
            mon_ok = m.group("mon") is None or _ABBR[m.group("mon")[:3].lower()] == month
            body, marker = _heading_body(m.group("rest"))
            note: str | None = None
            typo_key = next(
                (k for k in TYPO_DAYS if k[:3] == (year, month, day) and body.startswith(k[3])),
                None,
            )
            if typo_key is not None:
                note = f"heading printed as day {day}; the sequence makes it {TYPO_DAYS[typo_key]}"
                day = TYPO_DAYS[typo_key]
                stats.typo_dates_corrected += 1
            if mon_ok and last_day < day <= julian_month_days(year, month):
                # "Loth" is the Gutenberg text's misreading of "10th".
                more = [
                    int(t) if t else 10
                    for t in re.findall(r"(\d{1,2})\s?(?:st|nd|rd|th|d)|Loth", m.group("more"))
                ]
                through = more[-1] if more else None
                current = _Entry(year, month, day, through, marker, [body], [note] if note else [])
                if not entries and preamble:
                    current.paragraphs = [*preamble, body]
                entries.append(current)
                last_day = through or day
                continue
            if mon_ok and flat[:1].isdigit():
                stats.anomalies.append(f"{year}-{month:02d} out-of-sequence heading {flat[:50]!r}")
        if current is None:
            preamble.append(flat)
        else:
            current.paragraphs.append(flat)

    out: list[dict[str, object]] = []
    for e in entries:
        text = clean_text(_join_paragraphs(e.paragraphs), stats)
        record: dict[str, object] = {"date_julian": f"{e.year:04d}-{e.month:02d}-{e.day:02d}"}
        if e.through is not None:
            record["through_julian"] = f"{e.year:04d}-{e.month:02d}-{e.through:02d}"
        if e.marker is not None:
            record["marker"] = e.marker
            weekday = julian_weekday(e.year, e.month, e.day)
            low = e.marker.lower()
            named = [i for i, name in enumerate(_WEEKDAYS) if name in low and "whit" not in low]
            if named and named[0] != weekday:
                stats.anomalies.append(f"{record['date_julian']}: {e.marker!r} is another day")
        if e.notes:
            record["date_notes"] = "; ".join(e.notes)
        record["words"] = len(text.split())
        record["text"] = text
        out.append(record)
    return out, stats
