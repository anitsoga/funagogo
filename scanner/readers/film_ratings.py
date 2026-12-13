"""Review scores for films, from Rotten Tomatoes (free, no key). Not a reader itself.

    rating(title, year=None, fetch=None) -> (score out of 5, source text, url) | None

How: Rotten Tomatoes' search page lists matching films with their release year; the
best title (+year) match is opened, and its critics' *average rating* (out of 10, the
"Tomatometer" scorecard) is halved to give a score out of 5. When a film has no
average yet, the Tomatometer percentage / 20 is used instead. Films with fewer than
MIN_REVIEWS critic reviews get no score.

Each title is looked up at most once a week (once every 3 days while it has no score):
answers are kept in data/film_ratings.json. A lookup costs two page loads, so each run
does at most `budget` new lookups (see Budget); the rest wait for the next run.
"""
from __future__ import annotations

import difflib
import html
import json
import re
import time
import unicodedata
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "film_ratings.json"
KEEP_DAYS, KEEP_MISS_DAYS = 7, 3
MIN_REVIEWS = 5
SEARCH = "https://www.rottentomatoes.com/search?search={q}"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


class Budget:
    """How many new (network) lookups a caller may still make this run."""
    def __init__(self, n: int):
        self.left = n

    def take(self) -> bool:
        if self.left <= 0:
            return False
        self.left -= 1
        return True


DEFAULT_BUDGET = Budget(40)
_cache: dict | None = None
_errors = 0                  # network errors this run; after 3, no more lookups


# ---------------------------------------------------------------- cache

def _site_cache() -> dict:
    """On GitHub the data/ folder starts empty: fall back to a copy published with the site."""
    try:
        import tomllib
        domain = tomllib.loads((ROOT / "site.toml").read_text()).get("domain", "").strip().strip("/")
        if domain:
            return json.loads(_get(f"https://{domain}/data/film_ratings.json"))
    except Exception:
        pass
    return {}


def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE.read_text())
        except Exception:
            _cache = _site_cache()
    return _cache


def _save() -> None:
    try:
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(_load(), indent=0, ensure_ascii=False, sort_keys=True))
    except OSError:
        pass


# ---------------------------------------------------------------- matching

_NUM = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
        "7": "seven", "8": "eight", "9": "nine", "10": "ten", "ii": "two", "iii": "three",
        "iv": "four", "vi": "six", "vii": "seven", "viii": "eight", "ix": "nine"}


def norm(title: str) -> str:
    """Comparable form: no accents/punctuation, '&'->'and', 'Part 3'->'part three'."""
    s = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("dr.", "doctor" if s.startswith("dr.") else "drive")
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    words = [_NUM.get(w, w) for w in s.split()]
    return " ".join(words)


def search_title(title: str) -> str:
    """What to type into the search box: no bracketed bits, no 'Part' subtitles' punctuation."""
    s = re.sub(r"\s*[\[(][^\])]*[\])]", "", title)
    return re.sub(r"\s+", " ", s).strip() or title


def _forms(t: str) -> set[str]:
    """A normalised title, and without a possessive credit ("Tim Burton's The Nightmare...")."""
    n = norm(t)
    out = {n, n.removeprefix("the ")}
    m = re.match(r"^(?:[\w.-]+ ){0,3}[\w.-]+['’]s (.+)$", t.strip())
    if m:
        out |= {norm(m.group(1)), norm(m.group(1)).removeprefix("the ")}
    return out


def _similar(a: str, b: str) -> float:
    fa, fb = _forms(a), _forms(b)
    if fa & fb:
        return 1.0 if norm(a) == norm(b) else 0.97
    return max(difflib.SequenceMatcher(None, x, y).ratio() for x in fa for y in fb)


def _candidates(page: str) -> list[dict]:
    """Films (not TV) on a Rotten Tomatoes search page, in the site's own order."""
    m = re.search(r'<search-page-result[^>]*type="movie"[^>]*>(.*?)</search-page-result>', page, re.S)
    if not m:
        return []
    out = []
    for row in re.findall(r"<search-page-media-row(.*?)</search-page-media-row>", m.group(1), re.S):
        link = re.search(r'<a href="([^"]+)"[^>]*data-qa="info-name"[^>]*>\s*(.*?)\s*</a>', row, re.S)
        if not link:
            continue
        yr = re.search(r'release-year="(\d{4})"', row)
        out.append({"url": html.unescape(link.group(1)), "title": html.unescape(re.sub(r"\s+", " ", link.group(2)).strip()),
                    "year": int(yr.group(1)) if yr else None})
    return out


def _pick(cands: list[dict], title: str, year: int | None) -> list[dict]:
    """Candidates that match well enough, best first."""
    scored = []
    for i, c in enumerate(cands):
        sim = _similar(title, c["title"])
        if sim < 0.86:
            continue
        if year and c["year"] and abs(c["year"] - year) > 1:
            continue
        # exact titles first; with a known year, the closest year; else RT's own order
        yd = abs(c["year"] - year) if (year and c["year"]) else 0
        scored.append((-round(sim, 2), yd, i, c))
    return [c for *_, c in sorted(scored, key=lambda x: x[:3])]


def _score(page: str) -> tuple[float, str, dict] | None:
    m = re.search(r'id="media-scorecard-json"[^>]*>\s*(\{.*?\})\s*</script>', page, re.S)
    if not m:
        return None
    try:
        critics = json.loads(m.group(1)).get("criticsScore") or {}
    except json.JSONDecodeError:
        return None
    n = int(str(critics.get("reviewCount") or critics.get("ratingCount") or 0).replace(",", "") or 0)
    avg = critics.get("averageRating")
    pct = str(critics.get("scorePercent") or "").rstrip("%")
    if n < MIN_REVIEWS:
        return None
    info = {}
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            d = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and d.get("@type") == "Movie":
            ds = d.get("director") or []
            info["director"] = ", ".join(x.get("name", "") for x in (ds if isinstance(ds, list) else [ds])
                                         if isinstance(x, dict))
            info["name"] = d.get("name", "")
    try:
        a = float(avg) if avg else None
    except ValueError:
        a = None
    if a:
        return a / 2, f"Rotten Tomatoes critics {a:g}/10 ({pct}% of {n} reviews)", info
    if pct.isdigit():
        return int(pct) / 20, f"Rotten Tomatoes {pct}% of {n} critics", info
    return None


def _surnames(names: str) -> set[str]:
    """Name words of 3+ letters: matches 'Wong Kar Wai' with RT's 'Kar-Wai Wong'."""
    return {w for w in norm(names or "").split() if len(w) >= 3 and w != "and"}


# ---------------------------------------------------------------- fetching

def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def _fetcher(fetch):
    if fetch is None:
        return _get

    def f(url):
        out = fetch(url)
        return out[0] if isinstance(out, tuple) else out
    return f


def lookup(title: str, year: int | None = None, fetch=None, director: str | None = None):
    """Look a film up on Rotten Tomatoes now (no cache): (score/5, source, url) | None."""
    get = _fetcher(fetch)
    q = search_title(title)
    cands = _pick(_candidates(get(SEARCH.format(q=quote(q)))), q, year)
    want_dir = _surnames(director or "")
    fallback = None
    for c in cands[:2]:                       # second try only if the director disagrees
        time.sleep(0.3)
        got = _score(get(c["url"]))
        if not got:
            if want_dir:
                continue
            return None
        score, source, info = got
        if want_dir and info.get("director") and not (want_dir & _surnames(info["director"])):
            # cinemas sometimes credit the wrong person (Tim Burton for Henry Selick's film):
            # still trust the best match when its year agreed with the cinema's
            if fallback is None and year and c["year"]:
                fallback = (round(score, 2), source, c["url"])
            continue
        return round(score, 2), source, c["url"]
    return fallback


def rating(title: str, year: int | None = None, fetch=None, director: str | None = None,
           budget: Budget | None = None):
    """(score out of 5, source, url) for a film, or None. Cached in data/film_ratings.json."""
    if not title:
        return None
    cache = _load()
    key = f"{norm(search_title(title))}|{year or ''}"
    hit = cache.get(key)
    if hit:
        age = (date.today() - date.fromisoformat(hit["checked"])).days
        if age < (KEEP_DAYS if hit.get("r") else KEEP_MISS_DAYS):
            return tuple(hit["r"]) if hit.get("r") else None
    stale = tuple(hit["r"]) if hit and hit.get("r") else None       # better than nothing
    global _errors
    if _errors >= 3 or not (budget or DEFAULT_BUDGET).take():
        return stale
    try:
        r = lookup(title, year, fetch, director)
    except Exception:
        _errors += 1                          # refused or down: give up after 3 this run
        return stale
    cache[key] = {"checked": date.today().isoformat(), "r": list(r) if r else None,
                  "title": title, "year": year}
    _save()
    time.sleep(0.3)
    return r


if __name__ == "__main__":                    # python3 scanner/readers/film_ratings.py "Title" [year]
    import sys
    print(lookup(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None))
