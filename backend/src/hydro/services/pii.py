"""Masking of Vietnamese personal data before text reaches a language model or a log (YC 10.7)."""

import re
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict

_PATTERNS: dict[str, re.Pattern[str]] = {
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
    # Citizen ID: 12 digits starting with a 0xx province code.
    "CCCD": re.compile(r"(?<!\d)0\d{11}(?!\d)"),
    # Mobile numbers: 0 or +84 followed by a 3/5/7/8/9 network prefix.
    "SĐT": re.compile(r"(?<![\d+])(?:\+84|0)[ .-]?[35789](?:[ .-]?\d){8}(?!\d)"),
}


class MaskedText(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    counts: dict[str, int]


def mask_personal_data(
    text: str, extra_patterns: Mapping[str, re.Pattern[str]] | None = None
) -> MaskedText:
    """Replace personal data with typed placeholders such as [EMAIL]; counts are for auditing."""
    patterns = {**_PATTERNS, **(extra_patterns or {})}
    counts: dict[str, int] = {}
    for label, pattern in patterns.items():
        text, found = pattern.subn(f"[{label}]", text)
        if found:
            counts[label] = found
    return MaskedText(text=text, counts=counts)
