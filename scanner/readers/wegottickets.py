"""WeGotTickets venue pages (wegottickets.com/location/<id>), e.g. The 100 Club (339),
whose own site refuses scripted visits; WeGotTickets is its ticket seller.

The page's schema.org data has every night (a festival run is one entry per night) and
the descriptions, but gets noon shows wrong (12:30pm comes out as 00:30 the next day),
so dates and door times are taken from the page's own listing wherever a show has one
date. Acts are split out of billings like "Adult DVD + LEMONSUCKR" or
"TUESDAY BLUES: AYNSLEY LISTER".

    scan = "https://wegottickets.com/location/339"
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def _clean(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _short(text: str, limit: int = 400) -> str:
    text = _clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > limit // 3 else cut.rsplit(" ", 1)[0] + "…"


def _listing_starts(page: str) -> dict[str, list[str]]:
    """Title -> start times ('2026-12-13T12:30') of the page's single-date listings."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r'class="event_link">(.*?)</a>(.*?)<table class="venue-details">(.*?)</table>',
                         page, re.S):
        cells = [_clean(c) for c in re.findall(r"<td>(.*?)</td>", m.group(3), re.S)]
        if not cells or " to " in cells[0]:
            continue
        d = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})", cells[0])
        if not d or d.group(2).lower() not in MONTHS:
            continue
        try:
            day = date(int(d.group(3)), MONTHS[d.group(2).lower()], int(d.group(1)))
        except ValueError:
            continue
        t = re.search(r"(?:start time|door time):\s*(\d{1,2})(?::(\d{2}))?\s*([ap]m)",
                      " ".join(cells[1:]), re.I)
        start = day.isoformat()
        if t:
            h = int(t.group(1)) % 12 + (12 if t.group(3).lower() == "pm" else 0)
            start += f"T{h:02d}:{t.group(2) or '00'}"
        out.setdefault(_clean(m.group(1)).lower(), []).append(start)
    return out


def _acts(title: str) -> list[str]:
    """'TUESDAY BLUES: AYNSLEY LISTER' -> ['AYNSLEY LISTER']; 'A + B' -> ['A', 'B']."""
    t = re.sub(r"\s+@\s+.*$", "", title)                     # "... @ The 100 Club, London"
    t = t.split(":", 1)[1] if ":" in t else t
    names = [n.strip(" '\"") for n in re.split(r"\s+[+/]\s+", t)]
    return [n for n in names if n and not re.fullmatch(r"(tba|tbc|more tba|guests?|special guests?)", n, re.I)]


def read(url, fetch):
    page, _ = fetch(url)
    nodes = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        nodes += [n for n in (data if isinstance(data, list) else [data])
                  if isinstance(n, dict) and str(n.get("@type", "")).endswith("Event")]
    listed = _listing_starts(page)
    events, seen = [], set()
    for n in nodes:
        title = _clean(n.get("name", ""))
        own = listed.get(title.lower(), [])
        if len(own) == 1:
            start = own[0]
        else:
            try:
                start = datetime.fromisoformat(str(n.get("startDate", ""))).isoformat()
            except ValueError:
                continue
        if (title.lower(), start[:10]) in seen:          # e.g. a festival pass + that night's ticket
            continue
        seen.add((title.lower(), start[:10]))
        loc = n.get("location") or {}
        events.append({
            "title": title,
            "start": start,
            "url": n.get("url", ""),
            "venue": _clean(loc.get("name", "")) if isinstance(loc, dict) else "",
            "performers": _acts(title),
            "details": _short(n.get("description", "")),
        })
    return events
