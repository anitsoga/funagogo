"""London Symphony Orchestra (lso.co.uk/whats-on/): Barbican and LSO St Luke's.

The listing (/whats-on/page/N/) gives title, performers (subtitle), date and venue; the
programme (composer + work lines, then "Name role" lines) is in the event page's
"c-event-details" box, so each concert within DAYS_AHEAD is fetched. Tour dates
(Paris, ...) are skipped.
"""
from __future__ import annotations

import html
import re
import time
from datetime import date, datetime, timedelta

DAYS_AHEAD = 120
MAX_PAGES = 12
MAX_DETAILS = 120
SERIES = re.compile(r"radio 3|guest artist|associate artist|lecture series|discovery|recommended for", re.I)
LONDON = re.compile(r"barbican|st luke|london|southbank|royal festival|cadogan|wigmore", re.I)


def _clean(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    return re.sub(r"\s+", " ", s).strip()


def _when(text: str) -> str | None:
    """'Thursday 17 December 2026 • 7pm' -> '2026-12-17T19:00'."""
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})(?:\s*[•,]\s*(\d{1,2})(?:[.:](\d{2}))?\s*([ap]m))?", text, re.I)
    if not m:
        return None
    try:
        d = datetime.strptime(f"{m[1]} {m[2][:3]} {m[3]}", "%d %b %Y")
    except ValueError:
        return None
    if not m[4]:
        return f"{d:%Y-%m-%d}"
    h = int(m[4]) % 12 + (12 if m[6].lower() == "pm" else 0)
    return f"{d:%Y-%m-%d}T{h:02d}:{m[5] or '00'}"


def _cards(page: str) -> list[dict]:
    out = []
    for card in re.split(r'<div class="c-event-card c-col">', page)[1:]:
        link = re.search(r'<a class="c-event-card__link" href="([^"]+)"', card)
        title = re.search(r'<h3[^>]*c-event-card__title[^>]*>(.*?)</h3>', card, re.S)
        when = re.search(r'<p class="c-event-card__date">(.*?)</p>', card, re.S)
        if not (link and title and when):
            continue
        dates = [_when(x) for x in _clean(when.group(1)).split(" - ")]
        if not dates[0]:
            continue
        sub = _clean((re.search(r'<p class="c-event-card__subtitle">(.*?)</p>', card, re.S) or [None, ""])[1])
        venue = _clean((re.search(r'c-col-image__caption">(.*?)</div>', card, re.S) or [None, ""])[1])
        img = re.search(r'<img src="([^"?]+)', card)
        out.append({
            "title": _clean(title.group(1)),
            "start": dates[0],
            "end": dates[-1] if len(dates) > 1 else None,
            "url": link.group(1),
            "venue": venue,
            # the subtitle names the performers, unless it is a series label
            "performers": [] if SERIES.search(sub) else
                          [p.strip() for p in re.split(r",\s*|\s+and\s+|\s+&\s+", re.split(r"\.\s", sub)[0]) if p.strip()],
            "details": _clean((re.search(r'<p class="c-event-card__excerpt">(.*?)</p>', card, re.S) or [None, ""])[1]),
            "image": img.group(1) if img else "",
        })
    return out


def _programme(page: str) -> tuple[str, list[str]]:
    m = re.search(r'<div class="c-event-details[^"]*">(.*?)(?:<h2|</div>)', page, re.S)
    if not m:
        return "", []
    block = m.group(1)
    performers = [_clean(n) for n, role in
                  re.findall(r"<strong>([^<]{2,60})</strong>\s*([a-z][^<]{0,40})<", block)]
    text = _clean(re.sub(r"<br\s*/?>|</p>", " · ", block))
    text = re.sub(r"(\s*·\s*)+", " · ", text).strip(" ·")
    return text, [p for p in performers if p]


def read(url, fetch):
    today = date.today()
    horizon = today + timedelta(days=DAYS_AHEAD)
    base = url.split("?")[0].rstrip("/") + "/"
    cards = []
    for n in range(1, MAX_PAGES + 1):
        page, _ = fetch(base if n == 1 else f"{base}page/{n}/")
        found = _cards(page)
        cards += found
        if not found or min(c["start"][:10] for c in found) > horizon.isoformat():
            break
        if f"/page/{n + 1}/" not in page:
            break
        time.sleep(0.3)

    events, seen, fetched = [], set(), 0
    for ev in cards:
        if ev["url"] in seen or (ev["venue"] and not LONDON.search(ev["venue"])):
            continue
        if re.match(r"on tour\b", ev["title"], re.I):
            continue
        seen.add(ev["url"])
        if not today.isoformat() <= ev["start"][:10] <= horizon.isoformat():
            continue
        if fetched < MAX_DETAILS:
            fetched += 1
            time.sleep(0.3)
            try:
                prog, perf = _programme(fetch(ev["url"])[0])
                if prog:
                    ev["details"] = prog + (" — " + ev["details"] if ev["details"] else "")
                if perf:
                    ev["performers"] = perf
            except Exception:
                pass
        events.append(ev)
    return events
