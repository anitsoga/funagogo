"""Picturehouse cinemas in London (mainstream releases): only films with great reviews.

The chain's own site loads its listings from https://www.picturehouses.com/api/get-movies-ajax
(a POST; asking for all dates returns every Picturehouse at once). This reader keeps the
London cinemas, groups the screenings of the next two weeks by film, looks up each film's
review score (film_ratings.py) and returns one entry per film scoring at least MIN_RATING:
first screening -> last screening, at which Picturehouses, linked to the film's page.

Scan URL: https://www.picturehouses.com/whats-on (only used as the place's address).
"""
from __future__ import annotations

import json
import re
import time
from datetime import date
from urllib.parse import urlencode

from . import film_common as fc
from .film_ratings import Budget

MIN_RATING = 4.0            # out of 5; Rotten Tomatoes critics' average 8/10 and up
API = "https://www.picturehouses.com/api/get-movies-ajax"
LONDON = {                  # cinema id -> short name (ids from each cinema page's CINEMA_ID)
    "022": "Picturehouse Central", "004": "Ritzy", "010": "Hackney", "016": "The Gate",
    "020": "Clapham", "024": "Crouch End", "009": "East Dulwich", "029": "Finsbury Park",
    "021": "Greenwich", "023": "West Norwood", "031": "Ealing",
}


def _movies(cinema_id: str) -> list[dict]:
    raw = fc.fetch_bytes(API, data=urlencode({"start_date": "show_all_dates", "cinema_id": cinema_id}).encode(),
                         headers={"X-Requested-With": "XMLHttpRequest", "Origin": "https://www.picturehouses.com",
                                  "Referer": "https://www.picturehouses.com/whats-on",
                                  "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    data = json.loads(fc.decode(raw))
    return data.get("movies", []) if data.get("response") == "success" else []


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def read(url, fetch):
    movies = _movies("022")
    seen_ids = {s.get("CinemaId") for m in movies for s in m.get("show_times", [])}
    for cid in [c for c in LONDON if c not in seen_ids][:10]:   # in case the API starts filtering
        time.sleep(0.3)
        movies += _movies(cid)
    films: dict[str, dict] = {}
    for m in movies:
        shows = [s for s in m.get("show_times", [])
                 if s.get("CinemaId") in LONDON and s.get("date_f") and fc.in_window(s["date_f"])
                 and not s.get("SoldoutStatus")]
        if not shows:
            continue
        title, year, notes, tags = fc.clean_title(m.get("Title", ""))
        f = films.setdefault(title.lower(), {"title": title, "shows": [], "ids": [], "attrs": set(),
                                             "image": m.get("image_url", ""), "opening": []})
        f["shows"] += shows
        f["ids"].append(m.get("ScheduledFilmId"))
        f["opening"].append((m.get("OpeningDateOriginal") or "")[:10])
        f["attrs"] |= {a for s in shows for a in s.get("SessionAttributesNames", [])}
        f["year"] = f.get("year") or year
        if any(re.search(r"re-?release|anniversary|restor|remaster", n, re.I) for n in notes):
            f["attrs"].add("reDiscover")                 # its opening date is not its year
    budget = Budget(45)
    events = []
    for f in sorted(films.values(), key=lambda f: -len(f["shows"])):    # busiest first
        year = f["year"]
        if not year and not ({"reDiscover", "Rephouse"} & f["attrs"]):
            # a new release's UK opening date gives its year; re-releases' don't
            opened = max(f["opening"])
            if opened[:4].isdigit() and abs(int(opened[:4]) - date.today().year) <= 1:
                year = int(opened[:4])
        ev = {}
        fc.add_rating(ev, f["title"], year, "", budget)
        if ev.get("rating", 0) < MIN_RATING:
            continue
        shows = sorted(f["shows"], key=lambda s: s["Showtime"])
        where = sorted({LONDON[s["CinemaId"]] for s in shows}, key=list(LONDON.values()).index)
        first, last = shows[0], shows[-1]
        fmt = sorted({a for a in f["attrs"] if a in ("35mm", "70mm")})
        ev.update({
            "title": f["title"],
            "start": first["Showtime"][:16],
            "end": last["date_f"],
            "venue": "Picturehouse: " + ", ".join(where),
            "url": f"https://www.picturehouses.com/movie-details/000/{f['ids'][0]}/{_slug(f['title'])}",
            "image": f["image"],
            "tags": fmt,
            "details": f"{len(shows)} screening{'s' if len(shows) > 1 else ''} in the next two weeks at "
                       f"{', '.join(where)} (until {date.fromisoformat(last['date_f']).strftime('%-d %b')}).",
        })
        events.append(ev)
    return events
