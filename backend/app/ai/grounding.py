"""Grounding validator: rejects any digit or English number word not in allowed set."""

import re

_DIGIT_RE = re.compile(r"\d+")
_WORD_RE = re.compile(r"[a-zA-Z]+")

_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
    "century": 100,
    "dozen": 12,
    "pair": 2,
}


def extract_numbers(text: str) -> set[int]:
    """Extract all integer values written as digits or English number words."""
    found: set[int] = set()
    for m in _DIGIT_RE.findall(text):
        found.add(int(m))
    for w in _WORD_RE.findall(text.lower()):
        if w in _NUMBER_WORDS:
            found.add(_NUMBER_WORDS[w])
    return found


def validate_grounded_text(
    text: str,
    allowed_numbers: set[int],
    *,
    max_length: int | None = None,
) -> bool:
    """Return True only if text is non-empty, within max_length, and invents no numbers."""
    cleaned = text.strip()
    if not cleaned:
        return False
    if max_length is not None and len(cleaned) > max_length:
        return False
    found = extract_numbers(cleaned)
    return found.issubset(allowed_numbers)
