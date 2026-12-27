"""Finding a Constituency by its name or by its sitting Member's name.

Each word of the query must begin a word of the Member's name or the Constituency's
name, so partial names match, and initials and titles are optional: "Purandeswari",
"D Purandeswari", "Dr. D. Purandeswari" and "purande" all find "D. Purandeswari".
When nothing matches that way, near spellings are offered instead ("Purandeshwari").
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from doge.sansad import TITLES
from doge.slugs import ascii_fold

# How alike two words must be to count as a near spelling (difflib's ratio).
NEAR = 0.8

# How many names' words to remember: about twice the names of a full Lok Sabha.
NAMES_REMEMBERED = 2048


@dataclass(frozen=True)
class Searchable[T]:
    """A Constituency to search, with its sitting Member's name unless it is vacant."""

    item: T
    constituency: str
    state: str
    member: str | None


@dataclass(frozen=True)
class Found[T]:
    items: list[T]
    # True when nothing matched as written, and these are near spellings.
    near_spellings: bool


# A Constituency with the words of its name and of its Member's name.
type _Indexed[T] = tuple[Searchable[T], frozenset[str], frozenset[str]]


def search[T](query: str, candidates: Iterable[Searchable[T]]) -> Found[T]:
    """Constituencies whose name matches come first, in state order; then those whose
    Member's name matches, whole words before partial ones ("Singh" before
    "Singhal"), by name."""
    terms = _terms(query)
    if not terms:
        return Found([], near_spellings=False)
    indexed = [(c, _words(c.constituency), _words(c.member or "")) for c in candidates]

    def order(found: _Indexed[T]) -> tuple[bool, bool, str, str]:
        c, place, name = found
        by_place = all(any(w.startswith(t) for w in place) for t in terms)
        whole = all(t in place | name for t in terms)
        return (not by_place, not whole, *((c.constituency, c.state) if by_place else (c.member or "", "")))

    prefix_matches = _matching(terms, indexed, str.startswith)
    if prefix_matches:
        return Found([c.item for c, _, _ in sorted(prefix_matches, key=order)], near_spellings=False)
    near_matches = _matching(terms, indexed, lambda word, term: _near(term, word))
    return Found([c.item for c, _, _ in sorted(near_matches, key=order)], near_spellings=bool(near_matches))


def _matching[T](
    terms: Iterable[str], indexed: list[_Indexed[T]], matches: Callable[[str, str], bool]
) -> list[_Indexed[T]]:
    """Those with a matching word for every term. Many share a word, which is compared
    with each term once, and only while a Constituency with it is still in the running."""
    for term in terms:
        words = {word for _, place, name in indexed for word in place | name}
        matching = {word for word in words if matches(word, term)}
        indexed = [f for f in indexed if not (matching.isdisjoint(f[1]) and matching.isdisjoint(f[2]))]
        if not indexed:
            break
    return indexed


@lru_cache(maxsize=NAMES_REMEMBERED)
def _words(text: str) -> frozenset[str]:
    """The words of a name. Dotted initials also count joined up: "T.M." gives t, m and tm.
    Remembered by the name itself, so a load that changes a name cannot leave old words."""
    words: set[str] = set()
    for chunk in ascii_fold(text).split():
        parts = re.findall(r"[a-z0-9]+", chunk)
        words.update(parts)
        if len(parts) > 1:
            words.add("".join(parts))
    return frozenset(words)


def _terms(query: str) -> Sequence[str]:
    terms = re.findall(r"[a-z0-9]+", ascii_fold(query))
    without_titles = [term for term in terms if term not in TITLES]
    return list(dict.fromkeys(without_titles or terms))


def _near(term: str, word: str) -> bool:
    if word.startswith(term):
        return True
    if len(term) < 4:
        return False
    # A word no longer than the term is its own beginning, so there is only one to compare.
    return _alike(term, word) or (len(word) > len(term) and _alike(term, word[: len(term)]))


def _alike(term: str, word: str) -> bool:
    """Whether difflib's ratio, 2 * matching / (len(term) + len(word)), reaches NEAR. At most
    the shorter one's letters can match, and quick_ratio is never below ratio, so neither
    check before ratio turns away two words that it would accept."""
    if 2.0 * min(len(term), len(word)) / (len(term) + len(word)) < NEAR:
        return False
    matcher = SequenceMatcher(None, term, word)
    return matcher.quick_ratio() >= NEAR and matcher.ratio() >= NEAR
