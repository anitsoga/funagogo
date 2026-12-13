"""An artist's main genre, from the genres Deezer gives their albums (free, no key).

Used to put each gig on the right page: jazz/blues -> Jazz & bluesy, electronic -> Night out,
anything else -> Other gigs. Cached in data/genres.json.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import taste

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "genres.json"
GROUPS = {129: "jazz", 153: "blues", 106: "electronic", 113: "electronic", 116: "rap", 165: "r&b",
          169: "soul", 132: "pop", 152: "rock", 85: "rock", 197: "latin", 144: "reggae", 2: "african",
          98: "classical", 466: "folk", 84: "country", 75: "brazilian"}
_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        _cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    return _cache


def save() -> None:
    if _cache is not None:
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(_cache, indent=0, ensure_ascii=False, sort_keys=True))


def genre(name: str, pinned: dict | None = None) -> str | None:
    """'jazz', 'blues', 'electronic', 'rap', ... or None if Deezer doesn't know them."""
    cache = _load()
    key = taste.norm(name).lower()
    if key in cache:
        return cache[key]
    result = None
    try:
        artist = {"id": pinned[name]} if pinned and name in pinned else taste.deezer_artist(name)
        if artist:
            albums = taste.deezer(f"/artist/{artist['id']}/albums", limit=10).get("data", [])
            counts = Counter(GROUPS.get(a.get("genre_id"), "other") for a in albums if a.get("genre_id", -1) > 0)
            if counts:
                result = counts.most_common(1)[0][0]
    except Exception:
        return None                      # network trouble: decide without it, try again next run
    cache[key] = result
    return result
