"""A venue's page on DICE (dice.fm/venue/...), with each night's line-up.

The venue page lists the upcoming events (schema.org JSON-LD, no line-ups); each event's
own page has the line-up as JSON-LD `performer` (when the promoter filled it in). Event pages
are fetched for the soonest MAX_DETAILS events; otherwise the acts are taken from the title
("Phonox: Nicolas Lutz, Jade Seatle"), see _lineup.py.

    [[place]]
    name   = "Phonox"
    scan   = "https://dice.fm/venue/phonox-zd8e"
    reader = "dice_venue"

Find a venue's address by opening it on dice.fm (the part after /venue/).
"""
from __future__ import annotations

import json
import re
import time

from ._lineup import title_performers

MAX_DETAILS = 30
PAUSE = 0.3


def _jsonld(page: str) -> list:
    out = []
    for block in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        out += data if isinstance(data, list) else [data]
    return [d for d in out if isinstance(d, dict)]


def _first_image(v) -> str:
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("url", "")
    return str(v or "")


def _event(node: dict, venue_name: str) -> dict:
    loc = node.get("location") if isinstance(node.get("location"), dict) else {}
    return {
        "title": str(node.get("name") or "").strip(),
        "start": str(node.get("startDate") or ""),
        "end": str(node.get("endDate") or ""),
        "url": str(node.get("url") or ""),
        "venue": str(loc.get("name") or venue_name),
        "performers": [],
        "image": _first_image(node.get("image")),
    }


def read(url, fetch):
    page, _ = fetch(url)
    places = [d for d in _jsonld(page) if d.get("@type") == "Place"]
    if not places:             # e.g. a "Just a moment..." check page: fail, keep last results
        raise RuntimeError("no venue data on the DICE page (blocked or changed?)")
    venue_name = str(places[0].get("name") or "")
    nodes = places[0].get("event") or []
    events = [_event(n, venue_name) for n in nodes if isinstance(n, dict)]
    events = sorted((e for e in events if e["title"] and e["start"]), key=lambda e: e["start"])
    with_lineup = 0
    for i, ev in enumerate(events[:MAX_DETAILS]):
        if i >= 6 and not with_lineup:          # this venue never fills in line-ups (e.g. Phonox)
            break
        if not ev["url"]:
            continue
        time.sleep(PAUSE)
        try:
            detail, _ = fetch(ev["url"])
        except Exception:
            continue
        for node in _jsonld(detail):
            if str(node.get("@type", "")).endswith("Event"):
                ev["performers"] = [p.get("name") for p in node.get("performer") or []
                                    if isinstance(p, dict) and p.get("name")]
                if node.get("description"):
                    ev["details"] = str(node["description"])
                if node.get("url"):
                    ev["url"] = str(node["url"])
                with_lineup += bool(ev["performers"])
                break
    for ev in events:
        if not ev["performers"]:              # many venues leave DICE's line-up empty
            bare = re.sub(rf"\s+(?:at|@)\s+{re.escape(ev['venue'])}\s*$", "", ev["title"], flags=re.I)
            ev["performers"] = title_performers(bare)
    return events
