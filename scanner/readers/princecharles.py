"""Prince Charles Cinema: https://princecharlescinema.com/whats-on/

The what's-on page (Jacro WordPress plugin) lists every film with its year, director,
synopsis and each screening's date, time, format tags and booking link: one page load.
Sold-out screenings are skipped.
"""
from __future__ import annotations

import re

from . import film_common as fc
from .film_ratings import Budget

VENUE = "Prince Charles Cinema"


def read(url, fetch):
    page, _ = fetch(url)
    budget = Budget(10)
    events = []
    blocks = re.split(r'<div class="jacro-event ', page)[1:]
    for block in blocks:
        link = re.search(r'class="liveeventtitle" href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not link:
            continue
        film_url, raw_title = link.group(1), fc.text_of(link.group(2))
        title, year, notes, tags = fc.clean_title(raw_title)
        facts = [fc.text_of(x) for x in re.findall(
            r"<span>(.*?)</span>", (re.search(r'class="running-time">(.*?)</div>', block, re.S) or [None, ""])[1])]
        year = year or next((int(x) for x in facts if re.fullmatch(r"(19|20)\d{2}", x)), None)
        info = fc.text_of((re.search(r'class="film-info">(.*?)</div>', block, re.S) or [None, ""])[1])
        director = (re.search(r"Directed by (.+?)(?:\s{2,}|Starring|$)", info) or [None, ""])[1].strip()
        starring = (re.search(r"Starring (.+)$", info) or [None, ""])[1].strip()
        synopsis = (re.search(r'class="jacro-formatted-text">(.*?)</div>', block, re.S) or [None, ""])[1]
        runtime = next((x for x in facts if x.endswith("mins")), "")
        details = fc.describe(director and f"Dir. {director}", year, runtime,
                              synopsis=synopsis, notes=notes)
        cast = [c.strip() for c in starring.split(",") if c.strip()][:4]
        rated = None
        day = None
        for m in re.finditer(r'<div class="heading">(.*?)</div>|<li class="([^"]*)">(.*?)</li>', block, re.S):
            if m.group(1):
                day = fc.day_from_text(fc.text_of(m.group(1)))
                continue
            li = m.group(3)
            book = re.search(r'<a href="([^"]+)" class="film_book_button"', li)
            when = fc.time_24h(fc.text_of((re.search(r'class="time">(.*?)</span>', li, re.S) or [None, ""])[1]))
            if not (day and when and book and fc.in_window(day)):
                continue                      # sold out, past, or beyond two weeks
            fmt = [fc.text_of(t) for t in re.findall(r'<span class="tag [^"]*">(.*?)</span>', li)]
            ev = {"title": title, "start": f"{day.isoformat()}T{when}", "venue": VENUE,
                  "url": book.group(1), "details": details,
                  "tags": sorted(set(tags) | {t for t in fmt if t in ("35mm", "70mm")}
                                 | ({"Q&A"} if any("q&a" in t.lower() for t in fmt) else set()))}
            if cast:
                ev["cast"] = cast
            if rated is None:
                rated = {}
                fc.add_rating(rated, title, year, director, budget)
            ev.update(rated)
            events.append(ev)
    return events
