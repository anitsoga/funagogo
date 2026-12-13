"""Cadogan Hall (cadoganhall.com/whats-on/).

Events and dates come from the hall's ticketing system (Spektrix, public JSON at
tickets.cadoganhall.com/cadoganhall/api/v3/events), which also tags each event with a
genre, so pop/jazz/talks are skipped without fetching them. The programme and performers
are on the event's page on cadoganhall.com ("Programme" / "Performers" boxes).
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date, timedelta

API = "https://tickets.cadoganhall.com/cadoganhall/api/v3/events"
DAYS_AHEAD = 120
MAX_DETAILS = 100
VENUE = "Cadogan Hall"
NOT_CLASSICAL = re.compile(r"jazz|pop|rock|folk|talk|spoken|comedy|dance|film|musical theatre|"
                           r"family|crossover|world|blues", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _box(page: str, cls: str) -> str:
    m = re.search(rf'<div class="{cls}">(.*?)</div>', page, re.S)
    if not m:
        return ""
    body = re.sub(r'<p class="c-small-label">.*?</p>', "", m.group(1), flags=re.S)
    return body


def _programme(page: str) -> tuple[str, list[str]]:
    prog = _box(page, "prod__programme")
    lines = [_clean(x) for x in re.split(r"<br\s*/?>|</p>", prog)]
    works = [x for x in lines if x]
    perf = _box(page, "prod__performers")
    names = [_clean(n) for n in re.findall(r"<strong>(.*?)</strong>", perf, re.S)]
    if not names:
        names = [re.split(r"\s+(?=[a-z])", _clean(x))[0] for x in re.split(r"<br\s*/?>|</p>", perf)]
    return ("Programme: " + "; ".join(works) if works else ""), [n for n in names if n]


def read(url, fetch):
    today = date.today()
    horizon = today + timedelta(days=DAYS_AHEAD)
    text, _ = fetch(f"{API}?instanceStart_from={today.isoformat()}&instanceStart_to={horizon.isoformat()}")
    events, fetched = [], 0
    for e in json.loads(text):
        try:
            genre = f"{e.get('attribute_Genre1') or ''} {e.get('attribute_WebsiteCategory') or ''}".strip()
            web = (e.get("webUrl") or "").strip()
            if not web or NOT_CLASSICAL.search(genre):
                continue                     # merchandise/tours have no web page
            first, last = e.get("firstInstanceDateTime") or "", e.get("lastInstanceDateTime") or ""
            if not first or last[:10] < today.isoformat() or first[:10] > horizon.isoformat():
                continue
            ev = {
                "title": _clean(e.get("name")),
                "start": first[:16],
                "end": last[:16] if last[:10] != first[:10] else None,
                "url": web,
                "venue": VENUE,
                "image": e.get("imageUrl") or "",
                "details": _clean(e.get("htmlDescription") or e.get("description") or ""),
            }
            if fetched < MAX_DETAILS:
                fetched += 1
                time.sleep(0.3)
                try:
                    prog, perf = _programme(fetch(web)[0])
                except Exception:
                    prog, perf = "", []
                if prog:
                    ev["details"] = prog
                ev["performers"] = perf
            events.append(ev)
        except Exception:
            continue
    return events
