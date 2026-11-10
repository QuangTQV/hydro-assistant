"""Vietnamese text normalization and keyword terms for sparse (BM25-style) search.

Vietnamese words are often several syllables ("máy phát", "bạc hướng"), so syllable bigrams are
indexed next to single syllables. The search engine applies IDF; this module supplies saturated
term frequencies, which together approximate BM25 without a separate word segmenter.
"""

import hashlib
import re
import unicodedata
from collections import Counter

_SPACES = re.compile(r"\s+")
_WORD = re.compile(r"\w+", re.UNICODE)
_INDEX_MASK = 0x7FFFFFFF


def normalize(text: str) -> str:
    """NFC, case-folded, single-spaced text for matching quotes and terms."""
    return _SPACES.sub(" ", unicodedata.normalize("NFC", text).casefold()).strip()


def terms(text: str) -> Counter[str]:
    words = _WORD.findall(normalize(text))
    counts: Counter[str] = Counter(words)
    counts.update(f"{a}_{b}" for a, b in zip(words, words[1:], strict=False))
    return counts


def term_index(term: str) -> int:
    """Stable 31-bit index of a term, identical across processes and machines."""
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=4).digest()
    return int.from_bytes(digest, "big") & _INDEX_MASK


def sparse_weights(text: str, k1: float = 1.2) -> dict[int, float]:
    """Saturated term frequencies keyed by term index (hash collisions are summed)."""
    weights: dict[int, float] = {}
    for term, count in terms(text).items():
        index = term_index(term)
        weights[index] = weights.get(index, 0.0) + count * (k1 + 1) / (count + k1)
    return weights


def contains_quote(text: str, quote: str) -> bool:
    return normalize(quote) in normalize(text)
