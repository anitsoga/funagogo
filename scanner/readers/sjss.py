"""Sinfonia Smith Square, formerly St John's Smith Square (sinfoniasmithsq.org.uk/whats-on/).

The what's-on page is built in the browser, so this reads its data sources:
  * the ticketing system (Spektrix, public JSON) for names, dates, type and venue;
  * the site's WordPress REST API (/wp-json/wp/v2/Event) for the event pages' links.
Titles differ between the two ("Clare College - Angelus ad Virginem" vs "Angelus ad
Virginem"), so candidate pages are matched loosely and then checked against the date
on the page itself. Each matched page gives the repertoire list (composer + work) and
the performers (role / name).
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date, timedelta

SITE = "https://www.sinfoniasmithsq.org.uk"
API = "https://checkout.sinfoniasmithsq.org.uk/sinfoniasmithsquare/api/v3/events"
WP = SITE + "/wp-json/wp/v2/Event?per_page=100&page={}&_fields=link,title"
DAYS_AHEAD = 120
MAX_WP_PAGES = 5
MAX_DETAILS = 110
SKIP = re.compile(r"jazz|gospel|parade|film music|family", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _key(s: str) -> str:
    s = html.unescape(str(s or "")).lower().replace("’", "").replace("'", "")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _candidates(name: str, posts: dict[str, str]) -> list[str]:
    """Links of WP pages whose title matches the Spektrix name, best first."""
    full = _key(name)
    parts = [_key(p) for p in re.split(r"\s+[-–]\s+|:\s+", html.unescape(name)) if p.strip()]
    out = []
    for c in [full] + parts[::-1]:
        if c in posts and posts[c] not in out:
            out.append(posts[c])
    for k, link in posts.items():
        if len(k) > 8 and link not in out and (k in full or any(len(p) > 8 and p in k for p in parts)):
            out.append(link)
    return out[:4]


def _page_info(page: str) -> dict:
    dates = re.findall(r'<time datetime="(\d{4}-\d{2}-\d{2})(?:/(\d{4}-\d{2}-\d{2}))?"', page)
    works = []
    rep = re.search(r'<section class="section section--repertoire">(.*?)</section>', page, re.S)
    if rep:
        for li in re.findall(r"<li>(.*?)</li>", rep.group(1), re.S):
            head = _clean((re.search(r'<p class="repertoire-header">(.*?)</p>', li, re.S) or [None, ""])[1])
            rest = _clean(re.sub(r'<p class="repertoire-header">.*?</p>', "", li, flags=re.S))
            if head or rest:
                works.append(f"{head}: {rest}" if head and rest else head or rest)
    people = []
    dl = re.search(r'<dl class="post-details">(.*?)</dl>', page, re.S)
    if dl:
        for role, names in re.findall(r"<dt>(.*?)</(?:dt|p)>\s*<dd>(.*?)</dd>", dl.group(1), re.S):
            role = _clean(role)
            if role and not re.match(r"duration|price|age|running|programme|program|repertoire|music|works",
                                    role, re.I):
                people += [n.strip() for n in re.split(r",|\s+and\s+|\s+&\s+", _clean(names)) if n.strip()]
    sur = _clean((re.search(r'<p class="surtitle">(.*?)</p>', page, re.S) or [None, ""])[1])
    return {"dates": {d for pair in dates for d in pair if d}, "works": works, "people": people, "surtitle": sur}


def read(url, fetch):
    today = date.today()
    horizon = today + timedelta(days=DAYS_AHEAD)
    spektrix = json.loads(fetch(f"{API}?instanceStart_from={today.isoformat()}&instanceStart_to={horizon.isoformat()}")[0])

    posts: dict[str, str] = {}
    for n in range(1, MAX_WP_PAGES + 1):
        time.sleep(0.3)
        try:
            batch = json.loads(fetch(WP.format(n))[0])
        except Exception:
            break
        if not isinstance(batch, list) or not batch:
            break
        for p in batch:
            posts.setdefault(_key((p.get("title") or {}).get("rendered")), p.get("link") or "")
        if len(batch) < 100:
            break

    events, fetched, pages = [], 0, {}
    for e in sorted(spektrix, key=lambda x: x.get("firstInstanceDateTime") or ""):
        try:
            name = _clean(e.get("name"))
            kind = f"{e.get('attribute_Type') or ''} {e.get('attribute_Series') or ''}"
            if SKIP.search(name + " " + kind):
                continue
            first, last = e.get("firstInstanceDateTime") or "", e.get("lastInstanceDateTime") or ""
            if not first or last[:10] < today.isoformat() or first[:10] > horizon.isoformat():
                continue
            venue = (e.get("attribute_Venue") or "Smith Square Hall").strip()
            ev = {
                "title": name,
                "start": first[:16],
                "end": last[:16] if last[:10] != first[:10] else None,
                "url": url,
                "venue": f"{venue} (Sinfonia Smith Square)" if venue != "Smith Square Hall" else "Smith Square Hall",
                "image": e.get("imageUrl") or "",
                "details": _clean(e.get("htmlDescription") or ""),
            }
            for link in _candidates(name, posts):
                if link not in pages:
                    if fetched >= MAX_DETAILS:
                        break
                    fetched += 1
                    time.sleep(0.3)
                    try:
                        pages[link] = _page_info(fetch(link)[0])
                    except Exception:
                        pages[link] = {"dates": set()}
                info = pages[link]
                if first[:10] in info["dates"] or last[:10] in info["dates"]:   # right page
                    ev["url"] = link
                    if info["works"]:
                        ev["details"] = "Programme: " + "; ".join(info["works"])
                    ev["performers"] = info["people"] or ([info["surtitle"]] if info["surtitle"] else [])
                    break
            events.append(ev)
        except Exception:
            continue
    return events
