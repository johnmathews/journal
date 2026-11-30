# Demo corpora: sources and provenance

The two demo accounts replay two public-domain diaries. `pepys.json` and `dorothy.json` are
build outputs; regenerate them with (from `server/`):

```bash
uv run python scripts/demo/build_corpus.py \
    --pepys /path/to/4200-0.txt --dorothy /path/to/42856-0.txt \
    --out src/journal/demo/data/
```

The build refuses an input whose sha256 differs from the one below (`--allow-other-input` to
override, e.g. to review a new Gutenberg release). `DOROTHY-DATES.md` is written by the same
build; this file is written by hand.

## Inputs

| | Samuel Pepys | Dorothy Wordsworth |
| --- | --- | --- |
| Work | *Diary of Samuel Pepys, Complete* | *Journals of Dorothy Wordsworth*, Vol. I |
| Project Gutenberg ebook | #4200, file `4200-0.txt` (released June 2003, last updated 9 August 2016; produced by David Widger) | #42856, file `42856-0.txt` |
| Edition | Transcribed from the shorthand manuscript by Mynors Bright, edited with additions by Henry B. Wheatley (George Bell & Sons, 1893), with Lord Braybrooke's notes | Edited by William Knight (Macmillan, 1897) |
| Size | 6,800,859 bytes | 487,110 bytes |
| sha256 | `d05c0a16d92ddf91a0503b3679eb1a1a1dce2f9c4536b2ded8e83e94619649e5` | `39f7ddf2e331d5e652fee0ddff40b3bf1528857a27e257d8a202800aacdd6dc5` |
| Calendar of the dates | Julian (Old Style), year starting 1 January as Pepys kept it | Gregorian |

**Mirror.** gutenberg.org was down for maintenance when the texts were fetched (2026-11-30), so
both came from a Project Gutenberg mirror. The mirror's host name was not recorded at the time;
the sha256 values above are the record. To verify, download the same files from
<https://www.gutenberg.org/ebooks/4200> and <https://www.gutenberg.org/ebooks/42856> (or any
mirror) and compare hashes.

## Public-domain status

- **Pepys** (died 1703), **Mynors Bright** (died 1883), **Lord Braybrooke** (died 1858) and
  **Henry B. Wheatley** (died 1917). The edition was published in 1893. Out of copyright in the
  United States (published before 1931) and in the UK and EU (every contributor died more than
  70 years ago).
- **Dorothy Wordsworth** (died 1855) and **William Knight** (died 1916). Published in 1897.
  Out of copyright on the same grounds.

**Project Gutenberg's name and licence are not reproduced.** The corpus contains only the diary
text: the Gutenberg header, footer, licence, "Project Gutenberg" trademark, the transcriber's
notes and the Gutenberg editor's own additions (the "ETEXT EDITOR'S BOOKMARKS" lists) are
removed. Gutenberg's licence allows this for public-domain texts once its trademark is
stripped. A test (`tests/test_demo/test_corpus.py`) fails if "Project Gutenberg" appears in any
entry.

## What the build changes

### Pepys (`pepys.json`, 3,412 entries, Julian 1660-01-01 to 1669-05-31)

- **Kept:** Pepys's text, his "...." marks where Wheatley omitted passages, his copied letters,
  verses and accounts, and the heading's parenthetical ("(Lord's day)", "(Office day)",
  "(Shrove Tuesday)"), which also goes in the entry's `marker` field.
- **Removed:** Wheatley's leading day ordinal ("2nd.", "Jan. 1st"); every editorial note: 770
  indented block notes (a note runs to the next column-0 paragraph, because Wheatley's brackets
  do not always balance), 220 inline `--[...]--` notes, 1 column-0 `[Ed. note: ...]`, 132
  inline bracketed clarifications (more than three words, or a name after a name or pronoun:
  `he [Monk]`), and 5 indented quotations that are Braybrooke's illustrations (Rugge's
  *Diurnal*, a dictionary entry, Gray); the 9 yearly "ETEXT EDITOR'S BOOKMARKS" lists.
- **Unbracketed:** 582 short brackets that supply a missing word (`[not]`, `[Sir] W. Pen`,
  `F[l]eet`) keep the word, because deleting it can reverse the sentence.
- **Normalised:** hard-wrapped lines joined into paragraphs, and a sentence split by a removed
  note rejoined; Gutenberg's ASCII "L60" restored to "£60".
- **The year's preamble** ("Blessed be God, at the end of the last year...") opens the
  1 January 1660 entry.

**Dates.** Every heading is checked against the sequence of the month. Three misprinted
ordinals are corrected (4th → 14 November 1661, 10th → 20 May 1662, a repeated 5th → 6 December
1664), " 21St." (21 November 1662, a leading space and a capital S) is recovered, and "Loth" is
read as "10th". All 470 Sunday markers (Lord's day, Sunday, Whitsunday, Easter day) fall on Julian
Sundays, and every heading that names a weekday agrees with the Julian calendar.

**Days without an entry (27).** Checked in the text one by one:

| Days | What the text has |
| --- | --- |
| 1661-07-09 to 07-13, 07-17 to 07-19 | Inside two multi-day entries, "8th, 9th, 10th, 11th, 12th, 13th." and "16th, 17th, 18th, 19th." (Pepys at Brampton after his uncle's death). Each is one entry on its first day, with `through_julian` set. |
| 1661-11-26, 1662-03-25, 1662-05-13, 1662-08-16, 1662-11-19, 1663-08-30, 1664-09-04 | No heading for the day in this edition. The entry before ends and the next begins with no text between them, and no heading is hidden inside a paragraph. Whether Pepys skipped these days or Wheatley left them out cannot be told from this text. |
| 1668-04-11 | No heading, inside the run 10-19 April 1668 that Wheatley's note says is transcribed from rough notes in an account book. |
| 1668-09-30 to 10-10 | Pages Pepys left blank. Braybrooke's note: "no entry occurs for thirteen days, though there are several pages left blank... The pages left blank were never filled up" (the gap is 11 days, 30 September to 10 October). |

### Dorothy Wordsworth (`dorothy.json`, 446 entries, 1798-01-20 to 1803-01-11)

- **Used:** the Alfoxden journal (January–May 1798) and the four Grasmere journals (May 1800 –
  January 1803). **Excluded:** the Hamburg journal (September–October 1798) and the
  *Recollections of a Tour made in Scotland* (1803): travel writing, not day-by-day entries.
- **Removed:** the italic date headings (kept in `heading`, not in `text`), and a weekday word
  repeated after the heading ("_January 3rd._--Sunday."); Knight's 74 footnotes (some run over
  several paragraphs of quoted verse), 71 inline references (`[3]`, `[30a]`), one bracketed
  insertion, the 49 rows of asterisks marking his omissions, and Gutenberg's `_italic_` markers.
  Knight's "...." omission marks inside the text stay.
- **Dropped:** 1798-04-19, which Knight printed as "...." only.
- **Dates:** hand-checked; every decision and its reason is in
  [`DOROTHY-DATES.md`](DOROTHY-DATES.md) and in the entry's `date_notes`.

The cut text is Knight's 1897 selection, not the complete journals: Knight left out
"trivial details" (his preface), so some months are sparse, notably the second half of 1802.
