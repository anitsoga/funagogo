"""ICA (Institute of Contemporary Arts): https://www.ica.art/upcoming

/upcoming lists everything on, day by day; film items carry the title, season and
screening times. Each film's own page adds the "dir. X, Country 1963, ... 123 min." line
and the booking link, so it is loaded once per film shown in the next two weeks
(about 30-40 page loads). Without it the film still appears, linked to its page.
"""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin

from . import film_common as fc
from .film_ratings import Budget

VENUE = "ICA"
MAX_FILM_PAGES = 60


def _film_page(url: str, fetch) -> dict:
    try:
        page, _ = fetch(url)
    except Exception:
        return {}
    txt = fc.text_of(re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S))
    out = {}
    m = re.search(r"\bdir\.\s+([^,]{3,80}?),\s+([^.]{0,80}?)\b((?:19|20)\d{2})\b([^.]{0,120}?)(\d{2,3})\s*min", txt, re.I)
    if m:
        out.update(director=m.group(1).strip(), year=int(m.group(3)),
                   line=f"Dir. {m.group(1).strip()} · {m.group(2).strip().rstrip(',')} {m.group(3)} · {m.group(5)} min")
    book = re.search(r'location\.href="(/book/\d+)"', page)
    if book:
        out["book"] = urljoin(url, book.group(1))
    return out


def read(url, fetch):
    page, _ = fetch(url)
    budget = Budget(10)
    films: dict[str, dict] = {}
    pending = []
    for day_part in re.split(r'class="docket-date">', page)[1:]:
        day = fc.day_from_text(day_part[:day_part.find("<")])
        if not day or not fc.in_window(day):
            continue
        for item in re.split(r'<div class="item ', day_part)[1:]:
            if not item.startswith("films"):
                continue
            link = re.search(r'<a href="(/films/[^"]+)"><div class="item-info', item)
            raw = re.search(r'<div class="title ">(.*?)</div>', item, re.S)
            if not link or not raw:
                continue
            season = fc.text_of((re.search(r'<div class="title season-item">(.*?)</div>', item, re.S) or [None, ""])[1])
            parts = [fc.text_of(p) for p in re.split(r"</?br\s*/?>", raw.group(1), flags=re.I) if fc.text_of(p)]
            label = parts[:-1]                            # "UK PREMIERE", "Members' Screening"
            title, year, notes, tags = fc.clean_title(parts[-1] if parts else "")
            if any(re.search(r"premiere|preview", l, re.I) for l in label):
                tags = sorted(set(tags) | {"preview"})
            notes = [re.sub(r"\bUk\b", "UK", l.title()) if l.isupper() else l for l in label] \
                + notes + ([season] if season else [])
            desc = fc.text_of((re.search(r'<div class="description sans">(.*?)</div>', item, re.S) or [None, ""])[1])
            for t in re.findall(r'<div class="time-slot">(.*?)</div>', item, re.S):
                when = fc.time_24h(fc.text_of(t))
                if when:
                    film_url = urljoin(url, link.group(1))
                    films.setdefault(film_url, {})
                    pending.append((film_url, title, year, notes, tags, desc, f"{day.isoformat()}T{when}"))
    for i, film_url in enumerate(films):
        if i >= MAX_FILM_PAGES:
            break
        films[film_url] = _film_page(film_url, fetch)
        time.sleep(0.3)
    events, seen, rated = [], set(), {}
    for film_url, title, year, notes, tags, desc, start in pending:
        meta = films.get(film_url) or {}
        year = year or meta.get("year")
        link = meta.get("book") or film_url
        if (link, start[:10]) in seen:                    # same film twice in a day: keep both
            link = f"{link}#{start[11:]}"
        seen.add((link, start[:10]))
        ev = {"title": title, "start": start, "venue": VENUE, "url": link, "tags": tags,
              "details": fc.describe(meta.get("line", ""), synopsis=desc, notes=notes)}
        if title not in rated:
            rated[title] = {}
            fc.add_rating(rated[title], title, year, meta.get("director", ""), budget)
        ev.update(rated[title])
        events.append(ev)
    return events
