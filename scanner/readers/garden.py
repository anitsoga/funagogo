"""The Garden Cinema, Covent Garden: https://www.thegardencinema.co.uk/

The home page lists the programme day by day (`data-date="2026-12-13"`): each film with
its season, synopsis, "Director, Country, Year, Runtime." line and each screening's time,
type (Q&A, intro, ...) and booking link (Savoy). One page load; sold-out screenings skipped.
"""
from __future__ import annotations

import re

from . import film_common as fc
from .film_ratings import Budget

VENUE = "The Garden Cinema"


def read(url, fetch):
    page, _ = fetch(url)
    start = page.find("films-list__by-date films-list-block")
    end = page.find("films-list__by-title", start)
    section = page[start:end if end > 0 else None]
    budget = Budget(10)
    rated: dict[str, dict] = {}
    events = []
    for day_block in re.split(r'<div class="date-block" ', section)[1:]:
        d = re.match(r'data-date="(\d{4}-\d{2}-\d{2})"', day_block)
        if not d or not fc.in_window(d.group(1)):
            continue
        day = d.group(1)
        for film in re.split(r'<div class="films-list__by-date__film"', day_block)[1:]:
            link = re.search(r'class="films-list__by-date__film__title"><a\s+href="([^"]+)">(.*?)</a>', film, re.S)
            if not link:
                continue
            raw = re.sub(r'<span class="films-list__by-date__film__rating">.*?</span>', "", link.group(2), flags=re.S)
            title, year, notes, tags = fc.clean_title(fc.text_of(raw))
            season = fc.text_of((re.search(r'__season__link">.*?<a[^>]*>(.*?)</a>', film, re.S) or [None, ""])[1])
            stats = fc.text_of((re.search(r'__film__stats">(.*?)</div>', film, re.S) or [None, ""])[1]).rstrip(".")
            synopsis = (re.search(r'__film__synopsis synopsis">(.*?)</div>', film, re.S) or [None, ""])[1]
            # "Edward Yang, Taiwan, 1985, 120m" -> director first, year somewhere
            bits = [b.strip() for b in stats.split(",") if b.strip()]
            y = next((b for b in bits if re.fullmatch(r"(19|20)\d{2}", b)), None)
            year = year or (int(y) if y else None)
            director = bits[0] if bits and not re.search(r"\d", bits[0]) else ""
            details = fc.describe(stats, synopsis=synopsis,
                                  notes=notes + ([f"Part of {season}"] if season else []))
            image = (re.search(r'<img class="films-list__by-date__film__thumb"[^>]*src="([^"]+)"', film) or [None, ""])[1]
            for panel in re.split(r'<div class="screening-panel ', film)[1:]:
                kind = panel[:panel.find('"')]
                a = re.search(r'<a class="screening[^"]*" href="([^"]+)">\s*([\d:.]+)', panel)
                if not a or "sold-out" in kind:
                    continue
                when = fc.time_24h(a.group(2))
                if not when:
                    continue
                ptags = set(tags) | ({"Q&A"} if "q_and_a" in kind else set())
                extra = [x for x, k in (("intro", "intro"), ("pay what you can", "pay_what_you_can"),
                                        ("audio description", "audio_description"),
                                        ("baby screening", "baby_screening")) if k in kind]
                ev = {"title": title, "start": f"{day}T{when}", "venue": VENUE, "url": a.group(1),
                      "image": image, "tags": sorted(ptags),
                      "details": (", ".join(extra).capitalize() + ". " if extra else "") + details}
                key = f"{title}|{year}"
                if key not in rated:
                    rated[key] = {}
                    fc.add_rating(rated[key], title, year, director, budget)
                ev.update(rated[key])
                events.append(ev)
    return events
