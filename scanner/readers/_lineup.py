"""Shared helper (not a reader): guess the acts from a club night's title.

    "Phonox NYD: [GOO] Daniel Avery B2B Richard Fearless"  -> ["Daniel Avery", "Richard Fearless"]
    "Toy Tonics: Cody Currie, Special Guest, Kapote"        -> ["Cody Currie", "Kapote"]
    "Mungo's Hi Fi (All Night Long)"                         -> ["Mungo's Hi Fi"]

Used when a ticketing page has no proper line-up. It errs on the side of keeping words:
a wrong "name" simply never matches one of your artists.
"""
from __future__ import annotations

import re

_JUNK = re.compile(
    r"^(?:special guests?|guests?|more|\+? ?more|and more|many more|tba|tbc|more tba|more tbc|"
    r"friends|and friends|residents|all night long|all day long|closing party|opening party|"
    r"nye|nyd|new year'?s (?:eve|day)|launch|live|dj set|free entry|sold out|lineup|line up|"
    r"(?:\d+(?:st|nd|rd|th) )?birthday|.*\bbirthday\b.*|support|headliner|day ?party|after ?party)$",
    re.I)
_HARD = re.compile(r"\s*(?:,|\+|\||❊|•|·|/|;)\s*|\s+(?:-|–|—)\s+")
_SOFT = re.compile(r"\s*&\s*|\s+(?:b2b|b3b|x|vs\.?|with|and|presents|pres\.?|feat\.?|ft\.?)\s+", re.I)


def title_performers(title: str) -> list[str]:
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", title or "")
    if ": " in t and len(t.split(": ", 1)[0]) <= 40:        # "Series name: acts"
        t = t.split(": ", 1)[1]
    names = []
    parts = []
    for chunk in _HARD.split(t):
        pieces = _SOFT.split(chunk)
        parts += ([chunk] if len(pieces) > 1 and "&" in chunk else []) + pieces   # "Hipp-e & HALO" stays too
    for part in parts:
        part = re.sub(r"\s+", " ", part).strip(" -–—!*\"'")
        part = re.sub(r"\b(?:dj set|live set|live|all night long|ANL)$", "", part, flags=re.I).strip()
        if len(part) < 2 or _JUNK.match(part) or len(part) > 40 or len(part.split()) > 5:
            continue
        if part not in names:
            names.append(part)
    return names
