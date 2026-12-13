"""fabric (fabriclondon.com): the What's On page links to one page per night.

Each event page's description reads "Dec 18, 2026, 23.00 - 06.00; AAT - Dam Swindle - ..."
(date, opening hours and the full line-up), and og:title is the night's name.

    [[place]]
    name   = "fabric"
    scan   = "https://www.fabriclondon.com/whats-on"
    reader = "fabric"
"""
from __future__ import annotations

import html
import re
import time
from datetime import datetime, timedelta
from urllib.parse import urljoin

MAX_EVENTS = 60


def _meta(page: str, key: str) -> str:
    m = (re.search(rf'<meta[^>]+content="([^"]*)"[^>]+(?:name|property)="{key}"', page)
         or re.search(rf'<meta[^>]+(?:name|property)="{key}"[^>]+content="([^"]*)"', page))
    return html.unescape(m.group(1)).strip() if m else ""


def read(url, fetch):
    listing, _ = fetch(url)
    links = list(dict.fromkeys(re.findall(r'href="(/event/[^"#?]+)"', listing)))[:MAX_EVENTS]
    if not links:
        raise RuntimeError("no event links on fabric's What's On page (changed?)")
    events = []
    for i, path in enumerate(links):
        if i:
            time.sleep(0.3)
        link = urljoin(url, path)
        try:
            page, _ = fetch(link)
        except Exception:
            continue
        desc = _meta(page, "description")          # "Dec 18, 2026, 23.00 - 06.00; AAT - Dam Swindle"
        m = re.match(r"([A-Z][a-z]{2} \d{1,2}, \d{4}),?\s*(?:(\d{1,2})[.:](\d{2})\s*-\s*(\d{1,2})[.:](\d{2}))?\s*;?\s*(.*)",
                     desc, re.S)
        if not m:
            continue
        day = datetime.strptime(m.group(1), "%b %d, %Y")
        start = end = day.date().isoformat()
        if m.group(2):
            s = day.replace(hour=int(m.group(2)), minute=int(m.group(3)))
            e = day.replace(hour=int(m.group(4)), minute=int(m.group(5)))
            if e <= s:
                e += timedelta(days=1)
            start, end = s.isoformat(timespec="minutes"), e.isoformat(timespec="minutes")
        performers = [p.strip() for p in re.split(r"\s+-\s+|,\s+|\n", m.group(6)) if p.strip()]
        title = re.sub(r"\s*\|\s*Fabric London\s*$", "", _meta(page, "og:title"), flags=re.I)
        events.append({
            "title": title or ", ".join(performers[:4]),
            "start": start,
            "end": end,
            "url": link,
            "venue": "fabric",
            "performers": performers,
            "image": _meta(page, "og:image"),
        })
    return events
