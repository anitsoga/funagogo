"""Wigmore Hall (wigmore-hall.org.uk/whats-on).

The site embeds its data as JSON in <script id="props">:
  * the listing (/whats-on?startDate=YYYY-MM-DD&page=N gives N*12 items, cumulative,
    for N <= 5; larger N silently falls back to page 1) gives
    each concert's date, performers and a short composer summary ("Bach, Brahms and more");
  * each concert page (/whats-on/YYYYMMDDHHMM) gives the full repertoire with composers.

Detail pages are capped (MAX_DETAILS). Concerts whose summary is incomplete or is a theme
title ("Voyage around Dichterliebe") are fetched first; for the rest the summary, which
already names the composers, is used if the cap is reached.
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin

BASE = "https://www.wigmore-hall.org.uk"
DAYS_AHEAD = 120
MAX_DETAILS = 140
VENUE = "Wigmore Hall"
# Not concerts (or no repertoire to find): never worth a detail-page fetch.
NOT_CONCERT = re.compile(
    r"\b(talk|speaker|tour|workshop|tots|babies|famil(y|ies)|children|masterclass|"
    r"open rehearsal|study day|dementia|competition|awards?|for crying out loud)\b", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    return re.sub(r"\s+", " ", s).strip()


def _props(page: str) -> dict:
    m = re.search(r'<script id="props" type="application/json">(.*?)</script>', page, re.S)
    if not m:
        return {}
    text = m.group(1).replace("\\!", "!")        # an invalid JSON escape inside a code snippet
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def _performers_from_override(s: str) -> list[str]:
    """'Hana Chang <sub>violin</sub><sub>;</sub> Arthur Hinnewinkel <sub>piano</sub>' -> names."""
    s = re.sub(r"<sub>\s*;\s*</sub>", ";", s or "")
    s = re.sub(r"<sub>.*?</sub>", "", s)
    return [n for n in (_clean(x) for x in s.split(";")) if n]


def _parts(summary: str) -> list[str]:
    """'Bach, Brahms and Felix Mendelssohn' -> ['Bach', 'Brahms', 'Felix Mendelssohn']."""
    return [p.strip() for p in re.split(r",\s*|\s+and\s+", summary) if p.strip()]


def _complete_summaries(summaries: list[str]) -> set[str]:
    """Summaries that look like a full list of composers.

    Theme titles ("Poet's Love and Life", "Beethoven and Legacy") look like name lists
    too, so a part only counts as a composer if it appears in at least two different
    summaries this season (Brahms, R Schumann...); one-off words send the concert to
    the detail page instead.
    """
    seen: dict[str, int] = {}
    for sub in set(summaries):
        for p in set(_parts(sub)):
            seen[p] = seen.get(p, 0) + 1
    good = set()
    for sub in summaries:
        if not sub or sub.lower().endswith("and more") or re.search(r"[:’'!?]", sub):
            continue
        if all(seen.get(p, 0) >= 2 and len(p.split()) <= 3 for p in _parts(sub)):
            good.add(sub)
    return good


def _start_from(node: dict) -> str:
    m = re.search(r"/whats-on/(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})$", node.get("url") or "")
    if m:                                         # the URL carries the local start time
        return f"{m[1]}-{m[2]}-{m[3]}T{m[4]}:{m[5]}"
    return str(node.get("date") or "")


def _programme(page: dict) -> tuple[str, list[str]]:
    """Repertoire -> ('Composers: ... | Programme: ...', performers from credits)."""
    composers, works = [], []
    for r in page.get("repertoire") or []:
        if not isinstance(r, dict) or r.get("__typename") != "PerformanceRepertoireWork":
            continue
        names = [_clean(c.get("title")) for c in r.get("composers") or [] if isinstance(c, dict)]
        names = [n for n in names if n]
        for n in names:
            if n not in composers:
                composers.append(n)
        work = " - ".join(x for x in (_clean(r.get("cycle")), _clean(r.get("title"))) if x)
        if work:
            works.append(f"{' / '.join(names) or '?'}: {work}")
    performers = []
    for c in page.get("credits") or []:
        if isinstance(c, dict):
            artist = c.get("artist")
            name = _clean(artist.get("title") if isinstance(artist, dict) else c.get("text"))
            if name and name not in performers:
                performers.append(name)
    text = ""
    if composers:
        text = "Composers: " + ", ".join(composers) + ". Programme: " + "; ".join(works)
    return text, performers


def read(url, fetch):
    today = date.today()
    horizon = today + timedelta(days=DAYS_AHEAD)
    listing_url = url.split("?")[0]

    # 1. listing, in chunks of 60 by start date
    nodes: dict[str, dict] = {}
    start = today
    for _ in range(10):
        page, _ctype = fetch(f"{listing_url}?startDate={start.isoformat()}&page=5")
        items = ((_props(page).get("data") or {}).get("page") or {}).get("items") or {}
        edges = items.get("edges") or []
        last = None
        for e in edges:
            n = (e or {}).get("node") or {}
            if n.get("url"):
                nodes.setdefault(n["url"], n)
                last = _start_from(n)[:10] or last
        if not edges or not (items.get("pageInfo") or {}).get("hasNextPage") or not last:
            break
        last_day = date.fromisoformat(last)
        if last_day >= horizon or last_day <= start:
            break
        start = last_day
        time.sleep(0.3)

    events = []
    for n in nodes.values():
        st = _start_from(n)
        try:
            d = date.fromisoformat(st[:10])
        except ValueError:
            continue
        if d < today or d > horizon:
            continue
        title = _clean(n.get("title"))
        sub = _clean(n.get("subtitleText"))
        img = (n.get("listingImage") or {}).get("src") or ""
        events.append({
            "title": title,
            "start": st,
            "url": urljoin(BASE, n["url"]),
            "venue": VENUE,
            "performers": _performers_from_override(n.get("titleOverrideText") or "") or [title],
            "image": img,
            "details": sub,
        })
    events.sort(key=lambda e: e["start"])

    # 2. detail pages: concerts whose summary isn't a plain composer list first, then
    #    the rest, nearest first, up to MAX_DETAILS
    complete = _complete_summaries([e["details"] for e in events])
    concerts = [e for e in events if not NOT_CONCERT.search(e["title"] + " " + e["details"])]
    order = ([e for e in concerts if e["details"] not in complete]
             + [e for e in concerts if e["details"] in complete])
    fetched = 0
    for ev in order:
        if fetched >= MAX_DETAILS:
            break
        try:
            time.sleep(0.3)
            fetched += 1
            page = (_props(fetch(ev["url"])[0]).get("data") or {}).get("page") or {}
        except Exception:
            continue
        prog, perf = _programme(page)
        if prog:
            ev["details"] = (ev["details"] + ". " if ev["details"] else "") + prog
        if perf:
            ev["performers"] = perf
    return events
