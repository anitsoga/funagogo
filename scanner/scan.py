#!/usr/bin/env python3
"""Check the places in sources/*.toml for upcoming events; save them in data/<section>.json.

Usage:
  python3 scanner/scan.py               scan every section
  python3 scanner/scan.py music         scan one section
  python3 scanner/scan.py --try URL     show what the scanner finds on one page (saves nothing)
  python3 scanner/scan.py --try URL --reader NAME     same, using scanner/readers/NAME.py

How a page is read:
  1. If the place has `reader = "name"`, scanner/readers/name.py reads it (for sites
     the generic readers can't handle).
  2. Calendar feeds (.ics) are read directly.
  3. Otherwise the page's schema.org event data (JSON-LD) is read. Many venue and
     ticketing sites include it for Google; when a page has none, the scan reports
     "no events found" and that site needs its own reader.

If a page fails to load, the last events found on it are kept, so one broken site
never empties the listings. Standard library only: runs as-is on either Mac and on GitHub.
"""
from __future__ import annotations

import hashlib
import html
import importlib
import json
import re
import sys
import tomllib
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scanner"))     # so readers/ is found however this is started
SOURCES = ROOT / "sources"
DATA = ROOT / "data"
CONFIG = tomllib.loads((ROOT / "site.toml").read_text())
TZ = ZoneInfo(CONFIG.get("timezone", "Europe/London"))
HORIZON_DAYS = int(CONFIG.get("horizon_days", 365))
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def now() -> datetime:
    return datetime.now(TZ)


def fetch(url: str) -> tuple[str, str]:
    """Return (text, content type) for a URL."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,text/calendar,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type", "")
        charset = r.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, errors="replace"), ctype


# ---------------------------------------------------------------- small helpers

def _clean(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s).strip()


def _text(v) -> str:
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("name") or v.get("@value") or ""
    return _clean(str(v)) if v else ""


def _names(v) -> list[str]:
    items = v if isinstance(v, list) else [v]
    return [n for n in (_text(x) for x in items if x) if n]


def _link(v, base: str) -> str:
    if isinstance(v, list):
        v = v[0] if v else ""
    if isinstance(v, dict):
        v = v.get("url") or v.get("@id") or ""
    v = str(v or "").strip()
    return urljoin(base, v) if v and not v.startswith("_:") else ""


def _when(s) -> tuple[str, bool] | None:
    """ISO-ish date or datetime -> (ISO string in local time, all_day)."""
    if not s:
        return None
    s = str(s).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s, True
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{1,2}):(\d{2}))?", s)
        if not m:
            return None
        if not m.group(2):
            return m.group(1), True
        dt = datetime.fromisoformat(f"{m.group(1)}T{int(m.group(2)):02d}:{m.group(3)}")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat(timespec="minutes"), False


EVENT_FIELDS = {"title", "start", "end", "url", "venue", "performers", "image",
                "details", "cast", "rating", "rating_source", "tags", "booking"}


def make_event(title, start, end=None, url="", venue="", performers=(), image="",
               details="", cast=(), rating=None, rating_source="", tags=(), booking=None) -> dict | None:
    """Normalise one event. `start`/`end` are (iso, all_day) tuples or ISO strings.

    Optional extras, used for ranking and shown on the site:
      details        programme / description text (composers are found here)
      cast           famous names in it (theatre, film)
      rating         review score out of 5;  rating_source  where it's from
      tags           e.g. ["musical"]
      booking        theatre tickets: {"status": "booking" | "sold_out" | "announced",
                     "general"/"priority": on-sale ISO dates, "note": "Tickets on sale Spring 2027",
                     "dates": "Jun – Jul 2027" when only months are announced}
    """
    title = _clean(str(title or ""))
    start = _when(start) if isinstance(start, str) else start
    end = _when(end) if isinstance(end, str) else end
    if not title or not start:
        return None
    key = f"{url or title.lower()}|{start[0][:10]}"
    ev = {
        "id": hashlib.sha1(key.encode()).hexdigest()[:12],
        "title": title,
        "start": start[0],
        "all_day": start[1],
        "end": end[0] if end else "",
        "url": url,
        "venue": _clean(str(venue or "")),
        "performers": [p for p in performers if p and p.lower() != title.lower()],
        "image": image,
    }
    if details:
        ev["details"] = _clean(str(details))[:1500]
    if cast:
        ev["cast"] = [c for c in cast if c]
    if rating is not None:
        ev["rating"] = round(float(rating), 2)
        ev["rating_source"] = rating_source
    if tags:
        ev["tags"] = list(tags)
    if booking:
        ev["booking"] = dict(booking)
    return ev


def is_upcoming(ev: dict, today: date) -> bool:
    start = date.fromisoformat(ev["start"][:10])
    last = date.fromisoformat((ev.get("end") or ev["start"])[:10])
    return last >= today and start <= today + timedelta(days=HORIZON_DAYS)


# ---------------------------------------------------------------- JSON-LD reader

class _JsonLdBlocks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks: list[str] = []
        self._buf: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and (dict(attrs).get("type") or "").strip().lower() == "application/ld+json":
            self._buf = []

    def handle_data(self, data):
        if self._buf is not None:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._buf is not None:
            self.blocks.append("".join(self._buf))
            self._buf = None


def _loads_lenient(text: str):
    text = text.strip().removeprefix("<!--").removesuffix("-->").strip()
    for attempt in (text, re.sub(r",\s*([}\]])", r"\1", re.sub(r"[\x00-\x1f]", " ", text))):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            pass
    return None


def _is_event(node: dict) -> bool:
    t = node.get("@type")
    return any(isinstance(x, str) and x.endswith("Event") for x in (t if isinstance(t, list) else [t]))


def _walk(node, out: list):
    if isinstance(node, list):
        for x in node:
            _walk(x, out)
    elif isinstance(node, dict):
        if _is_event(node):
            out.append(node)
        for v in node.values():
            if isinstance(v, (dict, list)):
                _walk(v, out)


def events_from_jsonld(page: str, base_url: str) -> list[dict]:
    parser = _JsonLdBlocks()
    parser.feed(page)
    nodes: list[dict] = []
    for block in parser.blocks:
        _walk(_loads_lenient(block), nodes)
    events = []
    for n in nodes:
        loc = n.get("location")
        venue = _text(loc)
        if not venue and isinstance(loc, dict):
            venue = _text((loc.get("address") or {}).get("streetAddress") if isinstance(loc.get("address"), dict) else loc.get("address"))
        events.append(make_event(
            title=_text(n.get("name")),
            start=_when(n.get("startDate")),
            end=_when(n.get("endDate")),
            url=_link(n.get("url") or n.get("@id"), base_url),
            venue=venue,
            performers=_names(n.get("performer")),
            image=_link(n.get("image"), base_url),
        ))
    return [e for e in events if e]


# ---------------------------------------------------------------- iCal reader

def _ical_when(val: str, params: list[str]) -> tuple[str, bool] | None:
    if re.fullmatch(r"\d{8}", val):
        return f"{val[:4]}-{val[4:6]}-{val[6:]}", True
    m = re.fullmatch(r"(\d{8})T(\d{4})(\d{2})?(Z?)", val)
    if not m:
        return None
    dt = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M")
    if m.group(4):
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        tzid = next((p.split("=", 1)[1].strip('"') for p in params if p.upper().startswith("TZID=")), None)
        try:
            dt = dt.replace(tzinfo=ZoneInfo(tzid) if tzid else TZ)
        except Exception:
            dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat(timespec="minutes"), False


def events_from_ical(text: str, base_url: str) -> list[dict]:
    lines: list[str] = []
    for raw in text.splitlines():
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    unescape = lambda v: v.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    events, cur = [], None
    for line in lines:
        if line.strip() == "BEGIN:VEVENT":
            cur = {}
        elif line.strip() == "END:VEVENT" and cur is not None:
            def get(k):
                return cur.get(k, ("", []))
            events.append(make_event(
                title=unescape(get("SUMMARY")[0]),
                start=_ical_when(*get("DTSTART")),
                end=_ical_when(*get("DTEND")) if "DTEND" in cur else None,
                url=_link(get("URL")[0], base_url),
                venue=unescape(get("LOCATION")[0]),
            ))
            cur = None
        elif cur is not None and ":" in line:
            key, val = line.split(":", 1)
            name, *params = key.split(";")
            cur[name.upper()] = (val.strip(), params)
    return [e for e in events if e]


def find_calendar_feed(page: str, base_url: str) -> str | None:
    """A calendar-feed link on the page, e.g. WordPress 'The Events Calendar' (?ical=1)."""
    m = (re.search(r'<link[^>]+type="text/calendar"[^>]*href="([^"]+)"', page)
         or re.search(r'href="([^"]*(?:[?&]ical=1|\.ics)(?:[&?][^"]*)?)"', page, re.I))
    if not m:
        return None
    href = html.unescape(m.group(1)).replace("webcal://", "https://")
    return urljoin(base_url, href)


# ---------------------------------------------------------------- scanning

def scan_url(url: str, reader: str | None = None) -> list[dict]:
    if reader:
        module = importlib.import_module(f"readers.{reader}")
        found = [make_event(**{k: v for k, v in raw.items() if k in EVENT_FIELDS})
                 for raw in module.read(url, fetch)]
    else:
        text, ctype = fetch(url)
        if "calendar" in ctype or text.lstrip().startswith("BEGIN:VCALENDAR"):
            found = events_from_ical(text, url)
        else:
            found = events_from_jsonld(text, url)
            feed = None if found else find_calendar_feed(text, url)
            if feed:
                found = events_from_ical(fetch(feed)[0], feed)
    today = now().date()
    unique: dict[str, dict] = {}
    for ev in found:
        if ev and is_upcoming(ev, today):
            unique.setdefault(ev["id"], ev)
    return sorted(unique.values(), key=lambda e: e["start"])


def site_url() -> str:
    domain = (CONFIG.get("domain") or "").strip().strip("/")
    return f"https://{domain}" if domain else ""


def load_previous(slug: str) -> dict:
    """Last scan results: the local copy if there is one, otherwise the live site's."""
    local = DATA / f"{slug}.json"
    if local.exists():
        try:
            return json.loads(local.read_text())
        except json.JSONDecodeError:
            pass
    if site_url():
        try:
            return json.loads(fetch(f"{site_url()}/data/{slug}.json")[0])
        except Exception:
            pass
    return {}


def scan_section(slug: str) -> None:
    if not (SOURCES / f"{slug}.toml").exists():          # pages built from the others (New, ...)
        return
    cfg = tomllib.loads((SOURCES / f"{slug}.toml").read_text())
    previous = load_previous(slug).get("sources", {})
    stamp = now().isoformat(timespec="minutes")
    today = now().date()
    results = {}
    print(f"{slug}:")
    for place in cfg.get("place", []):
        urls = place.get("scan") or []
        for url in [urls] if isinstance(urls, str) else urls:
            old = previous.get(url)
            entry = {"place": place.get("name", url), "url": url, "checked_at": stamp}
            try:
                events = scan_url(url, place.get("reader"))
                # "first_seen" drives the New badge. A page scanned for the first time
                # sets the baseline, so adding a venue doesn't flood the site with New.
                seen = {e["id"]: e.get("first_seen") for e in (old or {}).get("events", [])}
                scanned_before = bool((old or {}).get("last_ok"))     # a failed first try doesn't count
                for ev in events:
                    ev["first_seen"] = seen.get(ev["id"], stamp if scanned_before else None)
                entry.update(
                    status="ok" if events else "empty",
                    message="" if events else "No events found on this page; it may need its own reader.",
                    events=events, last_ok=stamp)
            except Exception as exc:
                kept = [e for e in (old or {}).get("events", []) if is_upcoming(e, today)]
                entry.update(status="error", message=f"{type(exc).__name__}: {exc}"[:300],
                             events=kept, last_ok=(old or {}).get("last_ok"))
            results[url] = entry
            print(f"  {entry['status']:<5} {len(entry['events']):>3} events  {entry['place']}")
    DATA.mkdir(exist_ok=True)
    (DATA / f"{slug}.json").write_text(json.dumps(
        {"section": slug, "scanned_at": stamp, "sources": results}, indent=1, ensure_ascii=False))


def main(argv: list[str]) -> None:
    if argv[:1] == ["--try"]:
        args = argv[1:]
        reader = None
        if "--reader" in args:
            i = args.index("--reader")
            reader = args[i + 1]
            del args[i:i + 2]
        for url in args:
            events = scan_url(url, reader)
            print(f"{len(events)} upcoming events on {url}")
            for ev in events:
                extra = " | " + ev["details"][:80] if ev.get("details") else ""
                print(f"  {ev['start'][:16]:<16}  {ev['title'][:60]}  @ {ev['venue'][:25]}{extra}")
        return
    for slug in argv or CONFIG["sections"]:
        scan_section(slug)


if __name__ == "__main__":
    main(sys.argv[1:])
