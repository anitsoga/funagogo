"""St Martin-in-the-Fields (stmartin-in-the-fields.org/whats-on/).

The what's-on page is built in the browser, so this reads its two data sources:
  * the ticketing system (Spektrix, public JSON) for dates, category and ensemble;
  * the site's WordPress REST API (/wp-json/wp/v2/whatson) for each event's page link
    and description, which names the composers and works (prose, not a tidy list).
They are matched by title. Only the "Music" category is kept (no talks, café, cabaret).
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date, timedelta

API = "https://tickets.stmartin-in-the-fields.org/stmartininthefields/api/v3/events"
WP = ("https://www.stmartin-in-the-fields.org/wp-json/wp/v2/whatson"
      "?per_page=100&page={}&_fields=link,title,content")
DAYS_AHEAD = 120
MAX_WP_PAGES = 6
VENUE = "St Martin-in-the-Fields"
NOT_CLASSICAL = re.compile(r"cabaret|crypt lates|jazz|gospel|motown", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(str(s or "")).lower()).strip()


def read(url, fetch):
    today = date.today()
    horizon = today + timedelta(days=DAYS_AHEAD)
    text, _ = fetch(f"{API}?instanceStart_from={today.isoformat()}&instanceStart_to={horizon.isoformat()}")
    spektrix = json.loads(text)

    pages: dict[str, dict] = {}
    for n in range(1, MAX_WP_PAGES + 1):
        time.sleep(0.3)
        try:
            batch = json.loads(fetch(WP.format(n))[0])
        except Exception:
            break                                # past the last page (HTTP 400)
        if not isinstance(batch, list) or not batch:
            break
        for post in batch:
            pages.setdefault(_key((post.get("title") or {}).get("rendered")), post)
        if len(batch) < 100:
            break

    events = []
    for e in spektrix:
        try:
            if e.get("attribute_Category") != "Music":
                continue
            title = _clean(e.get("name"))
            series = f"{e.get('attribute_Series') or ''} {e.get('attribute_Genre') or ''}"
            if NOT_CLASSICAL.search(title + " " + series):
                continue
            first, last = e.get("firstInstanceDateTime") or "", e.get("lastInstanceDateTime") or ""
            if not first or last[:10] < today.isoformat() or first[:10] > horizon.isoformat():
                continue
            post = pages.get(_key(title)) or {}
            ensemble = (e.get("attribute_Ensemble") or "").strip()
            genre = (e.get("attribute_Genre") or "").strip()
            details = _clean((post.get("content") or {}).get("rendered"))
            if genre and genre != "Not Applicable":
                details = f"{genre}. {details}".strip()
            events.append({
                "title": title,
                "start": first[:16],
                "end": last[:16] if last[:10] != first[:10] else None,
                "url": post.get("link") or url,
                "venue": VENUE,
                "image": e.get("imageUrl") or "",
                "performers": [ensemble] if ensemble and ensemble not in ("Not Applicable", "SMITF PCC", VENUE) else [],
                "details": details,
            })
        except Exception:
            continue
    return events
