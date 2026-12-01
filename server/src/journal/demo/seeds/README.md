# Demo seeds

> Purpose
>
> The content that makes a demo account feel lived in before anyone logs in: a glossary of names and places for each
> diarist, and a few long-running storylines. This folder holds the data only; `journal/services/demo/seeds.py`
> applies it.

## 1. Layout

```
seeds/
  pepys/
    context/people.md  places.md  glossary.md
    storylines.json
  dorothy/
    context/people.md  places.md  glossary.md
    storylines.json
```

One folder per corpus (`pepys`, `dorothy`), named after the file in `../data/`.

## 2. Context files

Each `context/<name>.md` becomes one context file on the account, named by its file stem. The stem must match
`[A-Za-z0-9][A-Za-z0-9 _-]{0,47}`. Each file stays under 32 KB, and the three together under 100 KB.

The files are written in the diarist's own voice, as the glossary the diarist would keep: how names are spelled and
abbreviated in the text, who people are, where places are, and what the period words mean. The visitor sees them in
Settings, Context files, and OCR and transcription use them as priming text. Every name and place was checked
against the corpus text; the spelling is the text's spelling, variants included.

Format: one `#` title, then Markdown bullets of the form
`- **Name** (written: variant; variant) — who or what it is.` Plain Markdown, no HTML.

## 3. Storylines

`storylines.json` is a list of 3 to 5 storylines:

```json
[
  {
    "name": "The plague year",
    "description": "One or two plain sentences on what this thread follows.",
    "anchors": [["plague", "the plague", "sickness"], ["London"]]
  }
]
```

`anchors` is a list of slots. Each slot lists candidate entity names, best first. The first candidate that matches an
extracted entity's canonical name or alias (case-insensitive) fills the slot. A storyline is created when at least
one slot resolves. List the full name first and the diary's short forms after it.

## 4. How the seeds are applied

The demo maintenance cycle (`journal/services/demo/maintenance.py`) syncs the context files into the account every
night, so an edit here reaches the account the night after a deploy. It creates each storyline the account lacks (by
name), after the account's entries and entities exist, and queues one bootstrap for it; a storyline whose anchors
match no entity yet is tried again the next night. The storylines then live in the nightly snapshot, so a visitor's
change to one is undone and none is ever created twice. See `../../../../../docs/demo-accounts.md`.

## 5. Changing a seed

Edit the file in place and keep the checks above. After changing a name, grep the corpus (`../data/*.json`) for it.
Do not add a name that the text does not contain. A renamed storyline counts as a new one: the account keeps the old
one and gains the new.
