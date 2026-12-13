"""London Jazz List (londonjazzlist.co.uk): a curated listing of jazz gigs across London,
including venues whose own sites can't be read (e.g. Ronnie Scott's).

The site publishes its listings as one JSON file (gigs.json), fetched once per run.
Each gig links to the venue's own ticket page.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from urllib.parse import urljoin

HORIZON_DAYS = 120


def _split(acts: str) -> list[str]:
    return [a.strip() for a in re.split(r"\s*(?:,|/|\+|&| and | with )\s*", acts or "") if a.strip()]


def _time(raw: str) -> str:
    """'7.30pm', '19:30', '8pm', '7:30 PM', '7.30' -> 'HH:MM' (bare small hours mean evening)."""
    m = re.match(r"\s*(\d{1,2})(?:[.:](\d{2}))?\s*(am|pm)?", raw, re.I)
    if not m:
        return ""
    h, mins, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if half == "pm" and h < 12:
        h += 12
    elif half == "am" and h == 12:
        h = 0
    elif not half and 1 <= h <= 11:
        h += 12                       # gigs listed as "7.30" are in the evening
    return f"{h:02d}:{mins:02d}" if h < 24 and mins < 60 else ""


def read(url, fetch):
    text, _ = fetch(urljoin(url, "/gigs.json"))
    gigs = json.loads(text)
    today = date.today()
    last = today + timedelta(days=HORIZON_DAYS)
    out = []
    for g in gigs:
        if str(g.get("hidden", "")).lower() == "true":
            continue
        try:
            d = date.fromisoformat(str(g.get("date", ""))[:10])
        except ValueError:
            continue
        if not today <= d <= last:
            continue
        artist = (g.get("artist_name") or "").strip()
        title = (g.get("event_title") or "").strip() or artist
        if not title:
            continue
        hhmm = _time(g.get("start_time") or "")
        start = f"{d.isoformat()}T{hhmm}" if hhmm else d.isoformat()
        venue = (g.get("venue_name") or "").strip()
        if g.get("stage"):
            venue = f"{venue} ({g['stage'].strip()})"
        genre = " · ".join(x for x in (g.get("genre_tier1"), g.get("band_format")) if x)
        out.append({
            "title": title,
            "start": start,
            "url": g.get("ticket_url") or g.get("source_url") or "",
            "venue": venue,
            "performers": ([artist] if artist else []) + _split(g.get("supporting_acts", "")),
            "details": " — ".join(x for x in (genre, (g.get("description") or "").strip()) if x),
        })
    return out
