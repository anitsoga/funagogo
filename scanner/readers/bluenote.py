"""Blue Note London (42-49 St Martin's Lane, Covent Garden), bluenotejazz.com/london.

The What's On calendar is plain HTML, one page per month (?calendar_view&month=M&yr=Y):
each day lists the show, its page and set times. Each show page lists the artists
(one heading each) with a short bio, used for `performers` and `details`.
Tickets are sold on Ticketmaster; the club's own pages are what's read here.

    scan = "https://www.bluenotejazz.com/london/shows/"
"""
from __future__ import annotations

import html
import re
import time
from datetime import date
from urllib.parse import urljoin

BASE = "https://www.bluenotejazz.com/london/shows/"
MONTHS_AHEAD = 12          # months of calendar to read (stops early after 2 empty months)
MAX_DETAILS = 100          # show pages fetched per run
MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july",
               "august", "september", "october", "november", "december"]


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


def _time24(t: str) -> str | None:
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([AP]M)", t, re.I)
    if not m:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "PM" else 0)
    return f"{h:02d}:{m.group(2)}"


def _month_page(page: str, year: int, month: int) -> list[dict]:
    """Shows on one calendar page; [] if the page isn't the month asked for."""
    label = re.search(r"calendar-pagination.*?</a>\s*([A-Za-z]+)\s+(\d{4})\s*<a", page, re.S)
    if label and (label.group(1).lower() != MONTH_NAMES[month - 1] or int(label.group(2)) != year):
        return []
    shows = []
    for cell in re.split(r"<td\b", page)[1:]:
        cell = cell.split("</td>", 1)[0]
        day = re.search(r"<div class='day'>(\d{1,2})</div>", cell)
        if not day:
            continue
        when = date(year, month, int(day.group(1)))
        for m in re.finditer(r"<h3><a href='([^']+)'>(.*?)</a></h3>(.*?)(?=<h3>|$)", cell, re.S):
            times = [t for t in (_time24(x) for x in re.findall(r"<time>(.*?)</time>", m.group(3))) if t]
            img = re.search(r"data-src='([^']+)'", cell)
            shows.append({"date": when, "url": urljoin(BASE, html.unescape(m.group(1))),
                          "title": _clean(m.group(2)), "times": times,
                          "image": img.group(1) if img else ""})
    return shows


def _show_page(page: str) -> tuple[list[str], str]:
    """(artists, short description) from a show page."""
    artists = [_clean(a) for a in re.findall(
        r"<div class='col-7 artist-bio-wrap[^']*'>\s*<div class='inner'>\s*<h3>(.*?)</h3>", page, re.S)]
    prefix = re.search(r"<div class='prefix-text'>(.*?)</div>", page, re.S)
    # The page's own description block is house notes (arrival, food, prices);
    # the first artist bio is what describes the show.
    bio = re.search(r"<div class='artist-bio entry-content'>(.*?)</div>", page, re.S)
    text = _clean(bio.group(1)) if bio else ""
    if prefix and _clean(prefix.group(1)):
        text = f"{_clean(prefix.group(1))}. {text}".strip()
    names = []
    for a in artists:
        # "Yussef Dayes & Christone Ingram" is two people; "Mark Kavuma & The Banger Factory" is one act
        parts = [p.strip() for p in a.split(" & ")]
        if len(parts) > 1 and not any(re.match(r"(the|his|her|their|friends)\b", p, re.I) for p in parts[1:]):
            names += parts
        else:
            names.append(a)
    return list(dict.fromkeys(n for n in names if n)), _short(text)


def read(url, fetch):
    today = date.today()
    year, month = today.year, today.month
    shows, empty = [], 0
    for _ in range(MONTHS_AHEAD):
        page, _ = fetch(f"{BASE}?calendar_view&month={month}&yr={year}")
        found = [s for s in _month_page(page, year, month) if s["date"] >= today]
        shows += found
        empty = 0 if found else empty + 1
        if empty >= 2:
            break
        month, year = (1, year + 1) if month == 12 else (month + 1, year)
        time.sleep(0.3)

    info: dict[str, tuple[list[str], str]] = {}
    for link in dict.fromkeys(s["url"] for s in shows):
        if len(info) >= MAX_DETAILS:
            break
        try:
            info[link] = _show_page(fetch(link)[0])
        except Exception:
            info[link] = ([], "")
        time.sleep(0.3)

    events = []
    for s in shows:
        artists, text = info.get(s["url"], ([], ""))
        sets = " & ".join(s["times"])
        if len(s["times"]) > 1:
            text = f"Shows at {sets}. {text}".strip()
        start = s["date"].isoformat() + (f"T{s['times'][0]}" if s["times"] else "")
        events.append({"title": s["title"], "start": start, "url": s["url"],
                       "venue": "Blue Note London", "image": s["image"],
                       "performers": artists, "details": text})
    return events
