"""Barbican classical music (barbican.org.uk/whats-on/classical-music).

The listing (?page=0,1,...) gives title, date and link; each event page has "Programme"
and "Performers" lists (label = composer / name, value = work / role). Concerts by the
LSO or Philharmonia, and LSO St Luke's events, are dropped: their own readers list them.
"""
from __future__ import annotations

import html
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

BASE = "https://www.barbican.org.uk"
DAYS_AHEAD = 120
MAX_PAGES = 15
MAX_DETAILS = 120
LONDON_TZ = ZoneInfo("Europe/London")
LSO = re.compile(r"london symphony orchestra|\blso\b", re.I)
# Listed by their own readers (lso, philharmonia): skip here to avoid duplicates.
COVERED = re.compile(r"london symphony orchestra|philharmonia orchestra", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _local(iso: str) -> str:
    """'2026-12-22T19:30:00Z' -> local wall time '2026-12-22T19:30'."""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso[:16]
    if dt.tzinfo:
        dt = dt.astimezone(LONDON_TZ)
    return dt.strftime("%Y-%m-%dT%H:%M")


def _listing(page: str) -> list[dict]:
    out = []
    for art in re.split(r'<article class="listing--event">', page)[1:]:
        link = re.search(r'<a class="search-listing__link" href="([^"]+)"', art)
        title = re.search(r'<h2 class="listing-title[^"]*">(.*?)</h2>', art, re.S)
        times = re.findall(r'<time datetime="([^"]+)"', art)
        if not (link and title and times):
            continue
        img = re.search(r'<img[^>]+src="([^"]+)"', art)
        out.append({
            "title": _clean(title.group(1)),
            "start": _local(times[0]),
            "end": _local(times[-1]) if len(times) > 1 else None,
            "url": urljoin(BASE, link.group(1)),
            "venue": "Barbican",
            "image": urljoin(BASE, html.unescape(img.group(1))) if img else "",
            "details": _clean((re.search(r'<div class="search-listing__intro">.*?</p>\s*</div>\s*<div>(.*?)</div>', art, re.S) or [None, ""])[1]),
        })
    return out


def _lists(page: str) -> dict[str, list[tuple[str, str]]]:
    """{'Programme': [(composer, work), ...], 'Performers': [(name, role), ...]}"""
    out = {}
    for block in re.split(r'<div class="related-people">', page)[1:]:
        head = re.search(r'<h3 class="related-people__title">(.*?)</h3>', block, re.S)
        if not head:
            continue
        rows = []
        for li in re.findall(r"<li>(.*?)</li>", block.split("</ul>")[0], re.S):
            label = _clean((re.search(r'label-value-list__label">(.*?)</span>', li, re.S) or [None, ""])[1])
            value = _clean((re.search(r'label-value-list__value">(.*?)</span>', li, re.S) or [None, ""])[1])
            if label or value:
                rows.append((label, value))
        out[_clean(head.group(1))] = rows
    return out


def _venue(page: str) -> str:
    m = re.search(r'<h1.*?</h1>(.*?)Checking availability', page, re.S)
    room = _clean(m.group(1)).strip(" ,|") if m else ""
    room = re.sub(r"^.*?\d{2}:\d{2}\s*[,|]?\s*", "", room).strip(" ,")
    return f"Barbican {room}".strip() if room and len(room) < 40 else "Barbican"


def read(url, fetch):
    today = date.today()
    horizon = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    base = url.split("?")[0]
    cards = []
    for n in range(MAX_PAGES):
        page, _ = fetch(base if n == 0 else f"{base}?page={n}")
        found = _listing(page)
        cards += found
        if not found or min(c["start"][:10] for c in found) > horizon or f"page={n + 1}" not in page:
            break
        time.sleep(0.3)

    events, seen, fetched = [], set(), 0
    for ev in cards:
        if ev["url"] in seen or LSO.search(ev["title"] + " " + ev["url"]):
            continue
        seen.add(ev["url"])
        if (ev["end"] or ev["start"])[:10] < today.isoformat() or ev["start"][:10] > horizon:
            continue
        if fetched < MAX_DETAILS:
            fetched += 1
            time.sleep(0.3)
            try:
                page, _ = fetch(ev["url"])
            except Exception:
                page = ""
            lists = _lists(page)
            performers = [n for n, _ in lists.get("Performers", []) if n]
            if any(COVERED.search(p) for p in performers) or "St Luke" in _venue(page):
                continue
            works, composer = [], ""
            for label, value in lists.get("Programme", []):     # a composer's later works
                composer = label or composer                     # have an empty label
                if value and value.lower() != "interval":
                    works.append(f"{composer}: {value}" if composer else value)
                elif label and not value:
                    works.append(label)
            works = [w for w in works if not any(x.startswith(w + ": ") for x in works)]
            if works:
                ev["details"] = "Programme: " + "; ".join(works) + (" — " + ev["details"] if ev["details"] else "")
            ev["performers"] = performers
            if page:
                ev["venue"] = _venue(page)
        events.append(ev)
    return events
