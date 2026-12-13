"""Rio Cinema, Dalston: https://riocinema.org.uk/Rio.dll/WhatsOn

Rio's site runs on Savoy Systems, which puts every film and screening in the page as
JSON (`var Events = {...}`): title, year, director, synopsis, and per screening the date,
time, sold-out flag and booking link. One page load. Other Savoy cinema sites
(".../Name.dll/WhatsOn") should work with this reader too.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from . import film_common as fc
from .film_ratings import Budget


def read(url, fetch):
    page, _ = fetch(url)
    i = page.find("var Events =")
    if i < 0:
        return []
    data, _ = json.JSONDecoder().raw_decode(page[page.index("{", i):])
    venue = "Rio Cinema" if "riocinema" in url else ""
    budget = Budget(10)
    events = []
    for film in data.get("Events", []):
        title, year, notes, tags = fc.clean_title(film.get("Title", ""))
        y = re.match(r"(19|20)\d{2}$", str(film.get("Year") or "").strip())
        year = year or (int(y.group(0)) if y else None)
        director = fc.text_of(film.get("Director") or "")
        if director.lower() in ("various", "various various"):
            director = ""
        cert = re.search(r"\((U|PG|12A?|15|18|TBC)\)", film.get("Rating") or "")
        details = fc.describe(director and f"Dir. {director}", film.get("Year"), film.get("Country"),
                              film.get("RunningTime") and f"{film['RunningTime']} min",
                              cert and f"cert {cert.group(1)}",
                              synopsis=film.get("Synopsis") or "", notes=notes)
        rated = None
        for p in film.get("Performances", []):
            start = f"{p.get('StartDate')}T{p.get('StartTime', '')[:2]}:{p.get('StartTime', '')[2:4]}"
            if p.get("IsSoldOut") == "Y" or not p.get("StartDate") or not fc.in_window(p["StartDate"]):
                continue
            ptags = set(tags)
            if p.get("QA") == "Y":
                ptags.add("Q&A")
            ev = {"title": title, "start": start, "venue": venue or p.get("AuditoriumName", ""),
                  "url": urljoin(url, p.get("URL") or "") if p.get("URL") else film.get("URL", ""),
                  "image": film.get("ImageURL", ""), "details": details, "tags": sorted(ptags)}
            cast = [c.strip() for c in re.split(r",|/", film.get("Cast") or "") if c.strip()][:4]
            if cast:
                ev["cast"] = cast
            if rated is None:
                rated = {}
                if director or year:              # shorts programmes etc. have neither
                    fc.add_rating(rated, title, year, director, budget)
            ev.update(rated)
            events.append(ev)
    return events
