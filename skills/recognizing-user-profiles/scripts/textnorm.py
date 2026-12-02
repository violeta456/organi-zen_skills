"""Text normalization shared by the scripts: accents, words, plural-tolerant term matching.

Lists of terms (excluded topics, sensitive zone terms, first names) are matched against
words, never against raw text. Matching ignores case and accents, and treats simple Spanish
and English plurals as the same word: "iglesias" matches "iglesia", "hospitales" matches
"hospital", "therapies" matches "therapy".
"""

from __future__ import annotations

import re
import unicodedata


def strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in text if not unicodedata.combining(c))


def norm(text: str) -> str:
    """Lowercase, no accents, no surrounding spaces. Used as a comparison key."""
    return strip_accents(text).lower().strip()


def words(text: str) -> list[str]:
    """Lowercase words without accents, in order, nothing dropped."""
    return [w for w in re.split(r"[^a-z0-9]+", strip_accents(text).lower()) if w]


def singular(word: str) -> str:
    """A rough singular for Spanish and English plurals. Short words are left alone."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es") and word[-3] not in "aeiou":
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def variants(word: str) -> set[str]:
    """Forms of a word that count as the same term."""
    return {word, singular(word), word + "s", word + "es"}


def term_set(terms) -> set[str]:
    """Every accepted form of every single-word term, ready for matching."""
    out: set[str] = set()
    for term in terms:
        for w in words(term):
            out |= variants(w)
    return out


def matches(word: str, forms: set[str]) -> bool:
    return bool(variants(word) & forms)
