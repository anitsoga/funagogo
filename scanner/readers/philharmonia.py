"""Philharmonia Orchestra (philharmonia.co.uk/whats-on/).

The listing cards carry everything: date, venue, performers ("Name – conductor") and the
programme (composer + piece), across a few pages (/whats-on/page/N/). Concerts outside
London (Basingstoke, Leicester, tours...) are skipped.
"""
from __future__ import annotations

import html
import re
import time
from datetime import datetime

LONDON = re.compile(r"london|royal festival hall|queen elizabeth hall|purcell room|barbican|"
                    r"royal albert hall|southbank|cadogan|wigmore|kings place|smith square|"
                    r"walthamstow|lso st luke", re.I)
MAX_PAGES = 10


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    return re.sub(r"\s+", " ", s).strip()


def _when(text: str) -> str | None:
    """'Wednesday 30 December 2026, 7.30pm' -> '2026-12-30T19:30' (date only if no time)."""
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})(?:,\s*(\d{1,2})(?:[.:](\d{2}))?\s*([ap]m))?", text, re.I)
    if not m:
        return None
    try:
        d = datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%d %B %Y")
    except ValueError:
        return None
    if not m[4]:
        return f"{d:%Y-%m-%d}"
    h = int(m[4]) % 12 + (12 if m[6].lower() == "pm" else 0)
    return f"{d:%Y-%m-%d}T{h:02d}:{m[5] or '00'}"


def _cards(page: str) -> list[str]:
    return re.split(r'<div class="c-event-card"', page)[1:]


def _parse(card: str) -> dict | None:
    title = re.search(r'<h3 class="c-event-card__title">\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', card, re.S)
    when = re.search(r'<time class="c-event-card__date">(.*?)</time>', card, re.S)
    if not (title and when):
        return None
    dates = [_when(x) for x in _clean(when.group(1)).split(" - ")]
    if not dates or not dates[0]:
        return None
    venue = _clean((re.search(r'<span class="c-event-card__venue">(.*?)</div>', card, re.S) or [None, ""])[1])
    if venue and not LONDON.search(venue):
        return None
    performers = []
    art = re.search(r'<div class="c-event-card__artists">(.*?)</div>', card, re.S)
    if art:
        for line in re.split(r"<br\s*/?>|</p>", art.group(1)):
            name = re.split(r"\s+[–—-]\s+|\s+(?=choir$|chorus$)", _clean(line))[0].strip()
            if name and len(name) < 80:
                performers.append(name)
    works = []
    for li in re.findall(r"<li>(.*?)</li>", (re.search(r'<ul class="c-event-card__music">(.*?)</ul>', card, re.S) or [None, ""])[1], re.S):
        comp = _clean((re.search(r'c-event-card__composer">(.*?)</span>', li, re.S) or [None, ""])[1])
        piece = _clean((re.search(r'c-event-card__music-piece">(.*?)</span>', li, re.S) or [None, ""])[1])
        if comp or piece:
            works.append(f"{comp}: {piece}" if comp and piece else comp or piece)
    img = re.search(r'<img src="([^"]+)"', card)
    return {
        "title": _clean(title.group(2)),
        "start": dates[0],
        "end": dates[-1] if len(dates) > 1 and dates[-1] else None,
        "url": title.group(1),
        "venue": venue.replace(", London", ""),
        "performers": performers,
        "details": "Programme: " + "; ".join(works) if works else "",
        "image": img.group(1) if img else "",
    }


def read(url, fetch):
    events, seen, next_url = [], set(), url
    for _ in range(MAX_PAGES):
        if not next_url or next_url in seen:
            break
        seen.add(next_url)
        page, _ = fetch(next_url)
        for card in _cards(page):
            try:
                ev = _parse(card)
            except Exception:
                ev = None
            if ev:
                events.append(ev)
        nxt = re.search(r'<a class="next page-numbers" href="([^"]+)"', page)
        next_url = html.unescape(nxt.group(1)) if nxt else None
        time.sleep(0.3)
    return events
