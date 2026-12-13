"""London Philharmonic Orchestra (lpo.org.uk/whats-on/).

Each event card on the listing page carries the date, venue (data-location) and a
"Music & performers" panel: one list of composer + work, then one of performers. So a
single page gives everything. Tour dates and out-of-London venues (Eastbourne,
Brighton, Glyndebourne...) are skipped. If a London card has no programme, the event
page's JSON-LD (workPerformed / performer) is used instead.
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime

VENUES = {
    "royal-festival-hall": "Royal Festival Hall",
    "queen-elizabeth-hall": "Queen Elizabeth Hall",
    "queen-elizabeth-hall-foyer": "Queen Elizabeth Hall foyer",
    "purcell-room": "Purcell Room",
    "southbank-centre": "Southbank Centre",
}
MAX_DETAILS = 40
SKIP = re.compile(r"^private members", re.I)        # rehearsals for members only
ROLE = re.compile(r"^(conductor|presenter|narrator|director|leader|piano|violin|viola|cello|"
                  r"double bass|flute|oboe|clarinet|bassoon|horn|trumpet|trombone|harp|guitar|"
                  r"percussion|organ|soprano|mezzo-soprano|alto|contralto|countertenor|tenor|"
                  r"baritone|bass|bass-baritone|chorus|choir|orchestra|ensemble)\b", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    return re.sub(r"\s+", " ", s).strip()


def _venue(location: str) -> str:
    slugs = [x for x in location.split(",") if x and x != "london"]
    for s in slugs:
        base = re.sub(r"-\d+$", "", s)
        if base in VENUES:
            return VENUES[base]
    return (slugs[0].replace("-", " ").title() if slugs else "London")


def _when(text: str, day: str) -> str:
    """'Fri 15 Jan 2027, 8.00pm' -> '2027-01-15T20:00' (falls back to the card's data-date)."""
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4}),?\s+(\d{1,2})(?:[.:](\d{2}))?\s*([ap]m)", text, re.I)
    if m:
        try:
            d = datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%d %b %Y")
            h = int(m[4]) % 12 + (12 if m[6].lower() == "pm" else 0)
            return f"{d:%Y-%m-%d}T{h:02d}:{m[5] or '00'}"
        except ValueError:
            pass
    return day


def _lists(card: str) -> list[list[tuple[str, str]]]:
    """The <ul>s in the 'Music & performers' panel as [(span text, rest), ...]."""
    m = re.search(r'id="performers-repetoire-[^"]*"(.*?)<div class="links"', card, re.S)
    if not m:
        return []
    out = []
    for ul in re.findall(r"<ul>(.*?)</ul>", m.group(1), re.S):
        rows = []
        for li in re.findall(r"<li>(.*?)</li>", ul, re.S):
            sp = re.search(r"<span>(.*?)</span>", li, re.S)
            name = _clean(sp.group(1)) if sp else ""
            rest = _clean(re.sub(r"<span>.*?</span>", "", li, flags=re.S))
            rows.append((name, rest))
        out.append(rows)
    return out


def _from_detail(url: str, fetch) -> tuple[str, list[str]]:
    page, _ = fetch(url)
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        text = re.sub(r",\s*([}\]])", r"\1", re.sub(r"[\x00-\x1f]", " ", block))
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and node.get("@type") == "Event":
                works = [_clean(w.get("name")) for w in node.get("workPerformed") or [] if isinstance(w, dict)]
                perf = [_clean(p.get("name")).split(",")[0].strip()
                        for p in node.get("performer") or [] if isinstance(p, dict)]
                return ("Programme: " + "; ".join(w for w in works if w) if works else "",
                        [p for p in perf if p])
    return "", []


def read(url, fetch):
    page, _ = fetch(url)
    cards = re.split(r'<div\s+class="col-12 card-container card-event"', page)[1:]
    events, details_fetched = [], 0
    for card in cards:
        try:
            loc = (re.search(r'data-location="([^"]*)"', card) or [None, ""])[1]
            if "london" not in loc.split(","):
                continue
            day = (re.search(r'data-date="([^"]*)"', card) or [None, ""])[1]
            link = re.search(r'href="(https?://[^"#]*lpo\.org\.uk/event/[^"#]+)"', card)
            title = re.search(r"<h3[^>]*>(.*?)</h3>", card, re.S)
            if not (day and link and title):
                continue
            when_text = _clean((re.search(r'<p class="medium">\s*(?:<p class="medium">)?(.*?)</p>', card, re.S) or [None, ""])[1])
            img = re.search(r'data-src="([^"]+/wp-content/uploads/[^"]+)"', card)
            if SKIP.match(_clean(title.group(1))):
                continue
            lists = _lists(card)
            # usually [works, performers]; a list whose second column is all roles
            # ("conductor", "piano") is the performers even when it comes alone
            is_people = lambda rows: rows and all(ROLE.match(r.rstrip("*")) for _, r in rows)
            work_rows = [r for lst in lists if not is_people(lst) for r in lst][:30]
            people_rows = [r for lst in lists if is_people(lst) for r in lst]
            if len(lists) >= 2 and not people_rows:
                work_rows, people_rows = lists[0], lists[1]
            works = [f"{c}: {w}" if w else c for c, w in work_rows if c or w]
            performers = [n for n, _ in people_rows if n]
            details = "Programme: " + "; ".join(works) if works else ""
            ev = {
                "title": _clean(title.group(1)),
                "start": _when(when_text, day),
                "url": link.group(1),
                "venue": _venue(loc) if loc.strip(",") != "london" else _clean(title.group(1)),
                "performers": performers,
                "details": details,
                "image": html.unescape(img.group(1)).split("?")[0] if img else "",
            }
            if not details and details_fetched < MAX_DETAILS:
                details_fetched += 1
                time.sleep(0.3)
                try:
                    d, p = _from_detail(ev["url"], fetch)
                    ev["details"] = d
                    ev["performers"] = ev["performers"] or p
                except Exception:
                    pass
            events.append(ev)
        except Exception:
            continue
    return events
