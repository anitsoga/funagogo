"""PizzaExpress Live: Soho (Jazz Club, Dean Street), Holborn, Chelsea (The Pheasantry),
Piano Lounge (Leicester Square). pizzaexpresslive.com

The What's On page loads its listings from the site's own API, which is what this reads:
  api.pizzaexpresslive.com/products/search-event-information   every dated show (1 request)
  api.pizzaexpresslive.com/storefront/product/<slug>           one show's description
The scan URL can pick one venue the way the site's own filter does:
    scan = "https://www.pizzaexpresslive.com/whats-on?selectedVenue=Soho"
    (Soho, Holborn, Chelsea or Leicester Square; without it, every venue)
Billings like "Ian Shaw with Claire Martin" aren't split: the site gives no line-up.

    scan = "https://www.pizzaexpresslive.com/whats-on?selectedVenue=Holborn"
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date
from urllib.parse import parse_qs, quote, urlencode, urlparse

API = "https://api.pizzaexpresslive.com"
MAX_DETAILS = 100          # show descriptions fetched per run (soonest shows first)
VENUES = {
    "Soho": "PizzaExpress Jazz Club (Soho)",
    "Holborn": "PizzaExpress Live (Holborn)",
    "Chelsea": "The Pheasantry, PizzaExpress Live (Chelsea)",
    "Leicester Square": "Piano Lounge (Leicester Square)",
}
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
WEEKDAYS = {d: i for i, d in enumerate(
    ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"])}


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


def _date(text: str, today: date) -> date | None:
    """'Sunday 13th December' (no year) -> the next such date whose weekday matches."""
    m = re.match(r"\s*(\w+)\s+(\d{1,2})(?:st|nd|rd|th)?\s+(\w+)", text or "")
    if not m or m.group(3).lower() not in MONTHS:
        return None
    day, month = int(m.group(2)), MONTHS[m.group(3).lower()]
    weekday = WEEKDAYS.get(m.group(1).lower())
    fallback = None
    for year in range(today.year - 1, today.year + 3):
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        if (d - today).days < -3:
            continue
        if weekday is None or d.weekday() == weekday:
            return d
        fallback = fallback or d
    return fallback


def _time24(t: str) -> str:
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([AP]M)", t or "", re.I)
    if not m:
        return ""
    h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "PM" else 0)
    return f"T{h:02d}:{m.group(2)}"


def _product_text(raw: str) -> str:
    attrs = {a.get("attribute", {}).get("code"): a.get("value")
             for a in json.loads(raw).get("attributes", []) if isinstance(a, dict)}
    subtitle = _clean(str(attrs.get("post_title") or ""))
    text = _clean(str(attrs.get("introductory_copy") or ""))
    if not subtitle:
        return text
    stop = "" if subtitle[-1] in ".!?" else "."
    return f"{subtitle[:1].upper()}{subtitle[1:]}{stop} {text}".strip()


def read(url, fetch):
    venue = (parse_qs(urlparse(url).query).get("selectedVenue") or [""])[0]
    query = {"page": 1, "itemsPerPage": 1000, "expandDates": "true"}
    if venue:
        query["venue"] = venue
    data = json.loads(fetch(f"{API}/products/search-event-information?{urlencode(query)}")[0])
    # the API answers plain JSON (a list) or JSON-LD (a hydra collection) depending on Accept
    shows = data if isinstance(data, list) else data.get("hydra:member", [])
    today = date.today()

    details: dict[str, str] = {}
    for slug in dict.fromkeys(s.get("slug") for s in shows if s.get("slug")):
        if len(details) >= MAX_DETAILS:
            break
        time.sleep(0.3)
        try:
            details[slug] = _product_text(fetch(f"{API}/storefront/product/{quote(slug)}")[0])
        except Exception:
            details[slug] = ""

    times: dict[tuple, list[str]] = {}          # early and late shows of the same day
    for s in shows:
        key = (s.get("slug"), s.get("eventDate"), s.get("location"))
        t = _time24(s.get("showStartTime", ""))[1:]
        if t and t not in times.setdefault(key, []):
            times[key].append(t)

    events = []
    for s in shows:
        when = _date(s.get("eventDate", ""), today)
        if not when:
            continue
        subtitle = _clean(s.get("description") or "")
        text = details.get(s.get("slug"), "")
        if len(subtitle.split()) > 1 and subtitle.lower() not in text.lower():
            text = f"{subtitle}. {text}".strip(". ")
        sets = times.get((s.get("slug"), s.get("eventDate"), s.get("location")), [])
        if len(sets) > 1:
            text = f"Shows at {' & '.join(sets)}. {text}".strip()
        events.append({
            "title": s.get("name", ""),
            "start": when.isoformat() + _time24(s.get("showStartTime", "")),
            "url": f"https://www.pizzaexpresslive.com/whats-on/{s.get('slug', '')}",
            "venue": VENUES.get(s.get("location", ""), f"PizzaExpress Live ({s.get('location', '')})"),
            "image": s.get("imageUri", ""),
            "details": _short(text),
        })
    return events
