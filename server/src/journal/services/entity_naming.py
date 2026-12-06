"""Smart title-casing for entity canonical names.

Applied at write time in ``EntityStore.create_entity`` and
``EntityStore.update_entity``. Reads the operator-managed exception list from
``config/entity-casing-exceptions.toml``. Hot-reloadable via ``services.reload``.

Algorithm summary:
    1. Strip + collapse whitespace.
    2. Case-insensitive whole-string lookup in the exceptions table — exact
       preserved-case value wins.
    3. Word-by-word normalisation. For each word, in order:
       a. If the word is a fully-uppercase acronym (length > 1, e.g. ``NASA``,
          ``FOO``) — preserve verbatim.
       b. If the word has an *intra-word* uppercase — i.e. an uppercase letter
          appears AFTER a lowercase letter in the same word (e.g. ``iOS``,
          ``eBay``, ``McDonald's``, ``DeepMind``) — preserve verbatim.
       c. If the word is an article / preposition / Dutch particle in a
          non-leading position — lowercase.
       d. Otherwise — title-case. Hyphen-segments are title-cased independently
          (``anglo-saxon`` → ``Anglo-Saxon``). Apostrophe-suffixes (``'s``) keep
          the trailing letter lower because the apostrophe is not a word
          separator.

This per-word approach is what makes inputs like ``iOS app`` normalise correctly
to ``iOS App``. An older revision of this algorithm did a single whole-string
mid-word-uppercase check, which incorrectly froze the entire input verbatim
whenever any single word had non-leading uppercase.

The function is idempotent: ``smart_title_case(smart_title_case(x)) == smart_title_case(x)``.
"""

from __future__ import annotations

import logging
import re
import tomllib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)

# Articles / prepositions that are lowercased in non-leading positions.
_LOWERCASE_ARTICLES: frozenset[str] = frozenset({
    "of", "the", "and", "for", "in", "on", "at", "to", "with", "or", "by", "a", "an",
})

# Dutch place-name particles. Lowercased in non-leading positions.
_DUTCH_PARTICLES: frozenset[str] = frozenset({
    "van", "der", "de", "den", "het", "'t", "ten", "ter", "op", "aan",
})

# All particles checked in the algorithm.
_NON_LEADING_LOWERCASE: frozenset[str] = _LOWERCASE_ARTICLES | _DUTCH_PARTICLES

# Words that cannot be an entity name on their own, and that a name does
# not end with. Extraction once cut hallucinated names down to "The" or
# "And" because those were the only words of the name found in the quote.
FUNCTION_WORDS: frozenset[str] = _LOWERCASE_ARTICLES | frozenset({
    "from", "into", "about", "as", "but", "nor", "so", "than", "that", "this",
    "these", "those", "my", "his", "her", "its", "our", "their", "your",
    "over", "under", "after", "before", "against", "between", "through",
    "upon", "near", "off", "within", "without", "towards", "toward", "via",
})

_TOKEN_PUNCTUATION = ",.;:!?\"'()[]{}"


def _function_word_flags(name: str) -> list[bool]:
    tokens = (t.strip(_TOKEN_PUNCTUATION).lower() for t in name.split())
    return [t in FUNCTION_WORDS for t in tokens if t]


def is_function_words_only(name: str) -> bool:
    """True if every word of ``name`` is a function word ("The", "of the").

    An empty or blank name is not: there is nothing to judge.
    """
    flags = _function_word_flags(name)
    return bool(flags) and all(flags)


def ends_with_function_word(name: str) -> bool:
    """True if the last word of ``name`` is a function word ("Bank of")."""
    flags = _function_word_flags(name)
    return bool(flags) and flags[-1]


# Words a name is never cut down to on their own. The extraction repair
# step once cut "Colonel Blunt" to "Colonel" and "Lord Belasses" to
# "Lord"; each such entity then absorbed every later colonel or lord.
TITLE_WORDS: frozenset[str] = frozenset({
    "mr", "mrs", "ms", "miss", "master", "mistress", "madam", "madame",
    "sir", "dame", "lord", "lords", "lady", "ladies", "dr", "doctor",
    "rev", "reverend", "parson", "dean", "bishop", "archbishop",
    "captain", "capt", "colonel", "col", "general", "admiral",
    "rear-admiral", "vice-admiral", "major", "lieutenant", "sergeant",
    "commissioner", "alderman", "mayor", "judge", "duke", "duchess",
    "earl", "countess", "baron", "viscount", "marquis", "king", "queen",
    "prince", "princess", "st", "saint", "president", "secretary",
})
KINSHIP_WORDS: frozenset[str] = frozenset({
    "father", "mother", "wife", "husband", "brother", "sister", "son",
    "daughter", "uncle", "aunt", "cousin", "nephew", "niece", "mum",
    "mom", "dad", "grandfather", "grandmother", "grandson",
    "granddaughter", "father-in-law", "mother-in-law", "brother-in-law",
    "sister-in-law", "child", "children", "baby",
})
# Common nouns that are the tail of many names ("Lombard Street",
# "Povy's House"); on their own they name nothing in particular.
GENERIC_NOUNS: frozenset[str] = frozenset({
    "house", "home", "street", "lane", "road", "office", "inn", "hall",
    "court", "church", "chapel", "yard", "dock", "wharf", "stairs",
    "tower", "castle", "park", "garden", "bridge", "river", "field",
    "fields", "square", "gate", "market", "shop", "school", "abbey",
    "minster", "cathedral", "business", "affairs", "matters", "work",
    "meeting", "letter", "letters", "war", "night", "day", "money",
    "accounts", "isle", "island", "town", "city", "village", "committee",
    "council", "company", "society", "board",
})
_ARTICLES: frozenset[str] = frozenset({"the", "a", "an"})
_POSSESSIVE_SUFFIXES = ("'s", "\u2019s")
_QUOTE_MARKS = "\u2018\u2019\u201c\u201d"


def _bare_word(token: str) -> str:
    """Lowercase ``token`` without surrounding punctuation or a possessive."""
    word = token.strip(_TOKEN_PUNCTUATION + _QUOTE_MARKS).lower()
    for suffix in _POSSESSIVE_SUFFIXES:
        if word.endswith(suffix) and len(word) > len(suffix):
            return word[: -len(suffix)]
    return word


def is_too_generic_to_rename_to(name: str) -> bool:
    """True if ``name`` may not replace a longer name the AI gave.

    That is: it starts with a preposition or conjunction ("Of York"),
    ends with a function word ("Duke of"), or has no word that is more
    than a title, family word, generic noun, function word or initial
    ("Lord", "Sir W.", "Father", "House").
    """
    words = [_bare_word(t) for t in name.split()]
    words = [w for w in words if w]
    if not words:
        return True
    if words[0] in FUNCTION_WORDS - _ARTICLES or words[-1] in FUNCTION_WORDS:
        return True
    generic = TITLE_WORDS | KINSHIP_WORDS | GENERIC_NOUNS | FUNCTION_WORDS
    return all(w in generic or len(w) == 1 for w in words)


def _edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(
                previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb),
            ))
        previous = current
    return previous[-1]


def _same_word(name_token: str, quote_token: str) -> bool:
    """``quote_token`` is ``name_token`` in another spelling or an initial."""
    name_word, quote_word = _bare_word(name_token), _bare_word(quote_token)
    if not name_word or not quote_word:
        return False
    if name_word == quote_word:
        return True
    # "W." for William, "Ph." for Philip.
    is_initial = quote_token.rstrip(",;:!?)'\"").endswith(".") and len(quote_word) <= 3
    if is_initial and name_word.startswith(quote_word) and len(name_word) > len(quote_word):
        return True
    # Old spellings: "Colonell", "Streete", "Yorke", "Blunts".
    if quote_word.startswith(name_word) and len(quote_word) - len(name_word) <= 2:
        return True
    # Doubled letters: "Doggs", "Bellasses", "Somersett".
    if _undouble(name_word) == _undouble(quote_word):
        return True
    if min(len(name_word), len(quote_word)) >= 5:
        return _edit_distance(name_word, quote_word) <= 1
    return False


def _undouble(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", word)


def matches_with_spelling_variants(name: str, text: str) -> bool:
    """True if ``text`` has ``name`` word for word, allowing old
    spellings ("Lumbard Streete" for "Lombard Street") and initials
    ("Sir W. Coventry" for "Sir William Coventry").

    The words must be consecutive and inside one quotation: a closing
    quotation mark ends a name.
    """
    name_tokens = name.split()
    if not name_tokens:
        return False
    for segment in re.split("[\"\u201c\u201d]", text):
        tokens = segment.split()
        for start in range(len(tokens) - len(name_tokens) + 1):
            if all(
                _same_word(n, q)
                for n, q in zip(name_tokens, tokens[start:], strict=False)
            ):
                return True
    return False


def _word_should_preserve_verbatim(word: str) -> bool:
    """Return True if a word looks deliberately cased and should not be re-cased.

    Two cases qualify:
      - Fully uppercase, length > 1 (e.g. ``NASA``, ``FOO``, ``BBQ``) — acronym.
      - An uppercase letter appears after a lowercase letter in the same word
        (e.g. ``iOS``, ``eBay``, ``McDonald``, ``DeepMind``).

    Hyphens / apostrophes / digits do not break the scan: ``McDonald's`` and
    ``Pull-Up`` both qualify.
    """
    if not word:
        return False
    if len(word) > 1 and word.isupper():
        return True
    seen_lower = False
    for c in word:
        if c.islower():
            seen_lower = True
        elif c.isupper() and seen_lower:
            return True
    return False


def _capitalize_word(word: str) -> str:
    """Capitalize the first alphabetic char of a word, lowercase the rest.

    Hyphen-aware: each hyphen-separated segment is capitalized independently.
    Apostrophe-aware: ``john's`` becomes ``John's`` because we just upper-case the
    first character and lower-case the rest — the apostrophe is preserved in place.
    """
    if not word:
        return word
    if "-" in word:
        return "-".join(_capitalize_word(seg) for seg in word.split("-"))
    return word[0].upper() + word[1:].lower()


def smart_title_case(name: str, exceptions: dict[str, str] | None = None) -> str:
    """Apply smart title-casing to an entity name.

    See module docstring for the algorithm summary.

    Args:
        name: The raw canonical name as supplied by the LLM / caller.
        exceptions: Optional mapping of ``lowercased name -> preserved-case form``.
            Lookup is case-insensitive; the value is returned verbatim when matched.
            ``None`` is treated as an empty mapping.

    Returns:
        The normalized canonical name. Empty / whitespace-only input returns ``""``.
    """
    if exceptions is None:
        exceptions = {}
    if not name:
        return ""
    trimmed = re.sub(r"\s+", " ", name.strip())
    if not trimmed:
        return ""

    lower_key = trimmed.lower()
    if lower_key in exceptions:
        return exceptions[lower_key]

    words = trimmed.split(" ")
    out: list[str] = []
    for idx, word in enumerate(words):
        if not word:
            continue
        word_lower = word.lower()
        if idx > 0 and word_lower in _NON_LEADING_LOWERCASE:
            out.append(word_lower)
        elif _word_should_preserve_verbatim(word):
            out.append(word)
        else:
            out.append(_capitalize_word(word))
    return " ".join(out)


def load_entity_casing_exceptions(path: Path) -> dict[str, str]:
    """Load the exceptions TOML. Returns ``{lower_key: preserved_case_value}``.

    Returns an empty dict and logs a warning if the file doesn't exist or can't be
    parsed. The algorithm degrades gracefully without exceptions.
    """
    if not path.exists():
        logger.warning("Entity casing exceptions file not found: %s", path)
        return {}
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except (OSError, ValueError) as e:
        logger.warning("Failed to load entity casing exceptions from %s: %s", path, e)
        return {}
    raw = data.get("exceptions", {})
    if not isinstance(raw, dict):
        logger.warning(
            "Entity casing exceptions [exceptions] is not a table in %s", path
        )
        return {}
    return {str(k).lower(): str(v) for k, v in raw.items()}
