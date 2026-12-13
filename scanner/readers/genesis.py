"""Genesis Cinema, Mile End: https://www.genesiscinema.co.uk/whatson/all

Genesis runs on Admit One. /whatson/all lists each film with every screening (date,
time, screening-type icons, booking link); the home page adds a short synopsis and the
running time. Two page loads. The site sends Windows-1252 text labelled as Latin-1,
which is repaired here (curly quotes, dashes).
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from . import film_common as fc
from .film_ratings import Budget

VENUE = "Genesis Cinema"
ICONS = {"subtitled": "subtitled", "parent-and-baby": "parent & baby", "bar-events": "bar event",
         "studio-screening": "studio screen"}


def _repair(text: str) -> str:
    try:
        return fc.decode(text.encode("latin-1"))
    except UnicodeEncodeError:
        return text


def _synopses(home: str) -> dict[str, tuple[str, str]]:
    """event id -> (synopsis, running time) from the home page's day panels."""
    out = {}
    for block in re.split(r'<h2 class="text-black">', home)[1:]:
        eid = re.match(r'<a href="event/(\d+)">', block)
        if not eid or eid.group(1) in out:
            continue
        block = block[:4000]
        run = re.search(r"Running time: <span[^>]*>([^<]*)</span>", block)
        syn = re.search(r'<p class="text-black py-3 flex-grow">(.*?)<a ', block, re.S)
        out[eid.group(1)] = (fc.text_of(syn.group(1)) if syn else "", run.group(1).strip() if run else "")
    return out


def read(url, fetch):
    page = _repair(fetch(url)[0])
    try:
        info = _synopses(_repair(fetch(urljoin(url, "/"))[0]))
    except Exception:
        info = {}
    budget = Budget(10)
    events = []
    for block in re.split(r'<h1 class="pb-2">', page)[1:]:
        link = re.search(r'<a href="(/event/(\d+))">(.*?)</a>', block, re.S)
        if not link:
            continue
        film_url, eid = urljoin(url, link.group(1)), link.group(2)
        title, year, notes, tags = fc.clean_title(fc.text_of(link.group(3)))
        synopsis, runtime = info.get(eid, ("", ""))
        if not runtime:
            runtime = fc.text_of((re.search(r"Running time: </span><span[^>]*>(.*?)</span>", block, re.S)
                                  or [None, ""])[1])
        details = fc.describe(runtime, synopsis=synopsis, notes=notes)
        rated = None
        for day_m in re.finditer(r"<div>\s*([A-Z][a-z]+day \d{1,2} [A-Z][a-z]+ \d{4})\s*<div class=\"grid"
                                 r"(.*?)</div>\s*</div>", block, re.S):
            day = fc.day_from_text(day_m.group(1))
            if not day or not fc.in_window(day):
                continue
            for perf in re.finditer(r'<a class="[^"]*perfButton[^"]*" href="([^"]+)"[^>]*>(.*?)</a>',
                                    day_m.group(2), re.S):
                body = perf.group(2)
                when = fc.time_24h(fc.text_of(body))
                if not when or "soldOut" in body:
                    continue
                kinds = [v for k, v in ICONS.items() if f"perf-icon-set_{k}" in body]
                ev = {"title": title, "start": f"{day.isoformat()}T{when}", "venue": VENUE,
                      "url": perf.group(1), "tags": sorted(set(tags)),
                      "details": (", ".join(kinds).capitalize() + ". " if kinds else "") + details}
                if rated is None:
                    rated = {}
                    fc.add_rating(rated, title, year, "", budget)
                ev.update(rated)
                events.append(ev)
    return events
