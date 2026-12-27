"""Readable, lasting addresses for pages: "Tamil Nadu" → "tamil-nadu"."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache


def ascii_fold(text: str) -> str:
    """Lower case without accents: "Pondichéry" → "pondichery"."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


# Pages that list every Constituency make the same thousand or so addresses each time.
@lru_cache(maxsize=4096)
def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", ascii_fold(text)).strip("-")
