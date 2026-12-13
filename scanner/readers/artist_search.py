"""London gigs by the artists you listen to, from Songkick's London calendar.

Used by the "Other gigs" and "Night out" pages:

    [[place]]
    name    = "Songkick"
    scan    = "https://www.songkick.com/metro-areas/24426-uk-london"
    reader  = "artist_search"
    listing = true          # shows "<venue> · via Songkick"

The artists come from data/artists.json ({"artists": [{"name": ..., "score": ...}, ...]},
written by the main pipeline from Spotify + taste.toml).

Why the whole London calendar rather than one search per artist: Songkick's robots.txt
disallows /search, and its artist pages need Songkick's own numeric artist id. Its London
calendar is open, lists every gig with the full line-up (schema.org JSON-LD), and covers
all your artists at once in ~100 pages, whatever the length of the artist list.
Only events with one of your artists in the line-up are returned; add "#electronic" to the
URL to leave out acts Songkick files under other genres only (Night out).

Each page is fetched once per run even if several pages of the site use this reader.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin

ARTISTS_FILE = Path(__file__).resolve().parents[2] / "data" / "artists.json"
MAX_ARTISTS = 150        # top artists by score that count as "yours"
MAX_PAGES = 130          # Songkick shows 50 gigs a page; London has ~100 pages a year
HORIZON_DAYS = 365
PAUSE = 0.5              # seconds between pages

_cache: dict[str, list[dict]] = {}       # url -> every London gig, shared across sections


# ---------------------------------------------------------------- names

def norm(name: str) -> str:
    """'Fred again..' -> 'fred again';  'Bicep (DJ Set)' -> 'bicep';  'Sigur Rós' -> 'sigur ros'."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()
    s = re.sub(r"\((?:dj|live|hybrid|dj/live|live/dj|album launch|[^)]*\bset)\b[^)]*\)", " ", s)
    s = re.sub(r"\b(?:dj|live)\s+set\b", " ", s)
    s = s.replace("&", " and ").replace("’", "'")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"^the ", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def name_parts(performer: str) -> set[str]:
    """A line-up entry and its pieces: 'Four Tet b2b Floating Points' also counts as each name."""
    parts = {performer}
    parts |= set(re.split(r"\s+(?:b2b|b3b|vs\.?|x|×|with|feat\.?|ft\.?|presents)\s+|\s*[,+/]\s*|\s+&\s+",
                          performer, flags=re.I))
    return {n for n in (norm(p) for p in parts) if n}


def load_artists() -> dict[str, str]:
    """normalised name -> name as written in artists.json (top MAX_ARTISTS by score, plus Apple Music)."""
    if not ARTISTS_FILE.exists():
        raise FileNotFoundError("data/artists.json is missing (it is written from Spotify + taste.toml)")
    items = json.loads(ARTISTS_FILE.read_text()).get("artists", [])
    items = sorted((a for a in items if isinstance(a, dict) and a.get("name")),
                   key=lambda a: -float(a.get("score") or 0))
    # Apple Music library artists come on top of the cap, so they never push out current ones
    items = [a for a in items if a.get("source") != "apple"][:MAX_ARTISTS] + \
            [a for a in items if a.get("source") == "apple"]
    wanted = {}
    for a in items:
        key = norm(str(a["name"]))
        if key:
            wanted.setdefault(key, str(a["name"]))
    return wanted


# ---------------------------------------------------------------- Songkick calendar

def _jsonld_events(page: str) -> list[dict]:
    out = []
    for block in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and str(node.get("@type", "")).endswith("Event"):
                out.append(node)
    return out


def _gig(node: dict, base: str) -> dict | None:
    loc = node.get("location") if isinstance(node.get("location"), dict) else {}
    addr = loc.get("address") if isinstance(loc.get("address"), dict) else {}
    if str(addr.get("addressCountry") or "UK").upper() not in ("UK", "GB", "UNITED KINGDOM"):
        return None
    venue = str(loc.get("name") or "")
    acts = [p for p in node.get("performer") or [] if isinstance(p, dict) and p.get("name")]
    performers = [p["name"] for p in acts]
    genres = {p["name"]: [g for g in (p.get("genre") if isinstance(p.get("genre"), list) else [p.get("genre")]) if g]
              for p in acts}
    title = str(node.get("name") or "")
    if venue and title.endswith(f" @ {venue}"):
        title = title[: -len(venue) - 3]
    url = str(node.get("url") or "").split("?utm_")[0]
    image = node.get("image") if isinstance(node.get("image"), str) else ""
    return {
        "title": title or ", ".join(performers[:3]),
        "start": str(node.get("startDate") or ""),
        "end": str(node.get("endDate") or ""),
        "url": urljoin(base, url),
        "venue": venue,
        "performers": performers,
        "image": image,
        "_genres": genres,      # act -> Songkick's genres for it (dropped by scan.py)
    }


def london_calendar(url: str, fetch) -> list[dict]:
    """Every upcoming gig on the Songkick metro-area calendar at `url`."""
    if url in _cache:
        return _cache[url]
    today = date.today()
    mdy = lambda d: d.strftime("%m/%d/%Y")
    base = url.split("?")[0].split("#")[0]
    query = (f"filters%5BminDate%5D={quote(mdy(today), safe='')}"
             f"&filters%5BmaxDate%5D={quote(mdy(today + timedelta(days=HORIZON_DAYS)), safe='')}")
    gigs, last_page, page = [], 1, 1
    while page <= min(last_page, MAX_PAGES):
        if page > 1:
            time.sleep(PAUSE)
        text, _ = fetch(f"{base}?{query}&page={page}")
        nodes = _jsonld_events(text)
        if not nodes:
            if page == 1:      # blocked or redesigned: fail, so the last results are kept
                raise RuntimeError("Songkick's London calendar had no events (blocked or changed?)")
            break
        if page == 1:
            pages = [int(n) for n in re.findall(r"[?&;]page=(\d+)", text)]
            last_page = max(pages, default=1)
        gigs += [g for g in (_gig(n, base) for n in nodes) if g and g["start"]]
        page += 1
    _cache[url] = gigs
    return gigs


# ---------------------------------------------------------------- reader

def read(url, fetch):
    """`url#electronic`: of your artists' gigs, drop those where Songkick files every one of
    your matched acts under other genres only (acts with no genre on Songkick, common for
    smaller DJs, are kept). Used for Night out."""
    base, _, only = url.partition("#")
    only = {g.strip().lower() for g in only.split(",") if g.strip()}
    wanted = load_artists()
    if not wanted:
        return []
    found = []
    for gig in london_calendar(base, fetch):
        matched = {p for p in gig["performers"] + [gig["title"]] if name_parts(p) & wanted.keys()}
        if not matched:
            continue
        if only:
            genres = [gig["_genres"].get(p) or [] for p in matched]
            if not any(not g or only & {x.lower() for x in g} for g in genres):
                continue
        found.append(gig)
    return found
