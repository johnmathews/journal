"""Segment helpers for storyline chapters.

A chapter's narrative is a list of segment dicts. Each dict is either:

    {"kind": "text", "text": "..."}                 — plain prose
    {"kind": "citation", "entry_id": 42, "quote": "..."}  — cited excerpt

We keep segments as plain dicts (not dataclasses) because they're
serialised straight to JSON on the wire and into the
``storyline_chapters.segments_json`` column. Helpers here exist so
producers (the narrator, via ``StorylineEngine``) build well-shaped
dicts without re-inventing the keys each time.
"""

from __future__ import annotations

from typing import Any

SEGMENT_KIND_TEXT = "text"
SEGMENT_KIND_CITATION = "citation"


def text_segment(text: str) -> dict[str, Any]:
    """Build a plain-text segment. Empty/whitespace text is allowed but
    callers should avoid it — empty segments still render as a no-op
    on the webapp and just bloat the JSON."""
    return {"kind": SEGMENT_KIND_TEXT, "text": text}


def citation_segment(
    entry_id: int, quote: str, entry_date: str | None = None
) -> dict[str, Any]:
    """Build a citation segment. ``entry_id`` is the integer id of the
    source journal entry; the webapp renders this as a router link to
    ``/entries/{entry_id}``. ``quote`` is the verbatim excerpt from
    that entry that the citation refers to. ``entry_date`` is the
    ISO ``YYYY-MM-DD`` date of the cited entry — when present the
    webapp uses it for the absolute-date toggle on the curation
    panel and for the date eyebrows in the narrative panel. Optional
    so historical panels stored before the field existed still
    deserialise."""
    seg: dict[str, Any] = {
        "kind": SEGMENT_KIND_CITATION,
        "entry_id": int(entry_id),
        "quote": quote,
    }
    if entry_date is not None:
        seg["entry_date"] = str(entry_date)
    return seg
