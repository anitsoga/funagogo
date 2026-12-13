"""The Jazz Cafe, Camden (thejazzcafe.com).

The site is a WordPress app that loads its listings from its own JSON API, which is what
this reads (two or three requests in all):
  wp-json/modeng/v1/event-listing     every upcoming (event id, date)
  wp-json/wp/v2/event?include=...     those events: title, line-up, times, description
Shows the Jazz Cafe promotes at other venues are kept when they're in London (venue set
to that venue); ones elsewhere (Bristol, Manchester...) are dropped.

    scan = "https://thejazzcafe.com/"
"""
from __future__ import annotations

import html
import json
import re
import time
from urllib.parse import urlencode

API = "https://thejazzcafe.com/wp-json"
NOT_LONDON = re.compile(r"\b(bristol|manchester|birmingham|leeds|liverpool|glasgow|edinburgh|brighton|"
                        r"cardiff|nottingham|sheffield|newcastle|oxford|cambridge|bath|margate|dublin|"
                        r"paris|amsterdam|berlin)\b", re.I)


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


def _artist(name: str) -> str:
    """'Marc Ribot - Guitar' -> 'Marc Ribot'; 'Support: Mr Thing (DJ)' -> 'Mr Thing (DJ)'."""
    name = _clean(name)
    name = re.sub(r"^(support|special guests?|guests?|host(ed by)?|with|feat\.?|ft\.?|dj|"
                  r"musical director|md|vocals?|band)\s*:\s*", "", name, flags=re.I)
    name = re.split(r"\s+[-–—]\s+", name)[0].strip()
    if re.fullmatch(r"[+&]?\s*(and\s+)?(very\s+)?(special guests?|guests?|friends|more tba|tba|tbc)(\s*\(.*\))?", name, re.I):
        return ""
    return name


def _time(t) -> str:
    t = str(t or "").strip()
    m = re.match(r"(\d{1,2}):(\d{2})", t)
    return f"T{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def read(url, fetch):
    listing = json.loads(fetch(f"{API}/modeng/v1/event-listing")[0])
    ids = list(dict.fromkeys(str(x["id"]) for x in listing))
    events_by_id = {}
    for i in range(0, len(ids), 100):
        query = urlencode({"include": ",".join(ids[i:i + 100]), "per_page": 100,
                           "_fields": "id,link,title,acf"})
        for ev in json.loads(fetch(f"{API}/wp/v2/event?{query}")[0]):
            events_by_id[str(ev["id"])] = ev
        time.sleep(0.3)

    out, seen = [], set()
    for item in listing:
        ev = events_by_id.get(str(item["id"]))
        day = str(item.get("date") or "")
        if not ev or not re.fullmatch(r"\d{8}", day):
            continue
        acf = ev.get("acf") or {}
        external = (acf.get("external_show") or {}).get("venue_name") or ""
        if external and NOT_LONDON.search(external):
            continue
        title = _clean((ev.get("title") or {}).get("rendered", ""))
        key = (title.lower(), day, external.lower())     # the CMS has a few duplicate posts
        if key in seen:
            continue
        seen.add(key)
        two = acf.get("date_mode") == "two_shows"
        first = (acf.get("first_show") or {}).get("doors_time") if two else None
        second = (acf.get("second_show") or {}).get("doors_time") if two else None
        start = f"{day[:4]}-{day[4:6]}-{day[6:]}" + _time(first or acf.get("event_doors_time"))
        names = [_artist(x.get("artist_name", "")) for x in (acf.get("lineup") or []) if isinstance(x, dict)]
        text = _clean(acf.get("event_content") or "")
        eyebrow = _clean(acf.get("event_eyebrow") or "")
        if eyebrow:
            text = f"{eyebrow}. {text}"
        if two and first and second:
            text = f"Two shows, doors {first} and {second}. {text}"
        if external:                       # the page shows the place (Jazz Cafe), so say where
            text = f"At {external} (Jazz Cafe presents). {text}"
        image = (acf.get("event_image") or {}) if isinstance(acf.get("event_image"), dict) else {}
        out.append({
            "title": title,
            "start": start,
            "url": ev.get("link", ""),
            "venue": external or "Jazz Cafe",
            "image": (image.get("sizes") or {}).get("medium_large") or image.get("url", ""),
            "performers": list(dict.fromkeys(n for n in names if n)),
            "details": _short(text),
        })
    return out
