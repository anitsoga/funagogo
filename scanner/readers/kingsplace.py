"""Kings Place classical (kingsplace.co.uk/whats-on/classical/).

The listing (/whats-on/classical/page/N/, 24 per page) gives date, title and link; each
event page has two "nvtable" tables: programme (composer | work) and performers
(name | role).

The site runs a rate-sensitive bot check ("Checking your browser", HTTP 403) when
requests come quickly, so this reader waits PAUSE seconds between pages and stops
(keeping what it has) at the first refusal rather than retrying.
"""
from __future__ import annotations

import html
import re
import time
from datetime import date, timedelta

DAYS_AHEAD = 120
MAX_PAGES = 8
MAX_DETAILS = 100
PAUSE = 1.5
VENUE = "Kings Place"


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _listing(page: str) -> list[dict]:
    out = []
    for item in re.split(r'<div class="grid-item ', page)[1:]:
        when = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})', item)
        title = re.search(r'<h2 class="grid-item__title">(.*?)</h2>', item, re.S)
        link = re.search(r'class="btn fom" href="([^"]+)"', item)
        if not (when and title and link):
            continue
        img = re.search(r'data-src="([^"]+)"', item)
        out.append({
            "title": _clean(title.group(1)),
            "start": f"{when.group(1)}T{when.group(2)}",
            "url": link.group(1),
            "venue": VENUE,
            "image": img.group(1) if img else "",
            "details": _clean((re.search(r'<p class="synop">(.*?)</p>', item, re.S) or [None, ""])[1]),
        })
    return out


def _tables(page: str) -> list[list[tuple[str, str]]]:
    m = re.search(r'<div class="left__wrapper">(.*?)<div class="wysiwyg">', page, re.S)
    out = []
    for table in re.findall(r'<table class="nvtable">(.*?)</table>', m.group(1) if m else "", re.S):
        rows = [(_clean(th), _clean(td)) for th, td in
                re.findall(r"<th>(.*?)</th>\s*<td>(.*?)</td>", table, re.S)]
        out.append([r for r in rows if r[0] or r[1]])
    return out


def read(url, fetch):
    today = date.today()
    horizon = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    base = url.split("?")[0].rstrip("/") + "/"
    cards = []
    for n in range(1, MAX_PAGES + 1):
        try:
            page, _ = fetch(base if n == 1 else f"{base}page/{n}/")
        except Exception:
            if n == 1:
                raise                        # nothing at all: let the scan report it
            break
        found = _listing(page)
        cards += found
        if not found or max(c["start"] for c in found)[:10] > horizon or f"/page/{n + 1}/" not in page:
            break
        time.sleep(PAUSE)

    events, fetched, cache, refused = [], 0, {}, False
    for ev in cards:
        if not today.isoformat() <= ev["start"][:10] <= horizon:
            continue
        # one page serves repeat performances of the same concert
        if ev["url"] not in cache and fetched < MAX_DETAILS and not refused:
            fetched += 1
            time.sleep(PAUSE)
            try:
                cache[ev["url"]] = _tables(fetch(ev["url"])[0])
            except Exception:
                refused = True               # bot check kicked in: stop asking
        tables = cache.get(ev["url"]) or []
        if tables:
            works = [f"{c}: {w}" if c and w else c or w for c, w in tables[0]]
            ev["details"] = "Programme: " + "; ".join(works) + (" — " + ev["details"] if ev["details"] else "")
            people = [r for t in tables[1:] for r in t]
            ev["performers"] = [n for n, _ in people if n]
        events.append(ev)
    return events
