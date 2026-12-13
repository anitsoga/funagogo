"""Cafe OTO, Dalston (cafeoto.co.uk).

The listing (/events/, then ?page=2, 3...) gives each event's date line and title; each
event page lists the artists separately (one heading each, linked to /artists/) and an
introduction, used for `performers` and `details`. Multi-day events become one event
with an end date.

    scan = "https://www.cafeoto.co.uk/events/"
"""
from __future__ import annotations

import html
import re
import time
import urllib.error
from datetime import date
from urllib.parse import urljoin

BASE = "https://www.cafeoto.co.uk/events/"
MAX_PAGES = 10
MAX_DETAILS = 120
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
DAY = r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})"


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


def _start_time(text: str) -> str:
    """'7.30pm' -> 'T19:30'; '2–5pm' -> 'T14:00'; '8.30–3am' -> 'T20:30'."""
    toks = re.findall(r"(\d{1,2})(?:[.:](\d{2}))?\s*(am|pm)?", text, re.I)
    if not toks:
        return ""
    h, mins, suffix = int(toks[0][0]), toks[0][1] or "00", toks[0][2].lower()
    if not suffix:
        nxt = next((t for t in toks[1:] if t[2]), None)
        if nxt:
            suffix = nxt[2].lower()
            if h % 12 > int(nxt[0]) % 12:            # runs past noon / midnight
                suffix = "pm" if suffix == "am" else "am"
        else:
            suffix = "pm"
    if h > 12:
        return ""
    h = h % 12 + (12 if suffix == "pm" else 0)
    return f"T{h:02d}:{mins}"


def _dates(line: str) -> tuple[str, str] | None:
    """Date line -> (start, end) ISO strings; end is '' for single-day events."""
    low = line.lower()
    rng = re.search(r"(?<!\d)(\d{1,2})\s*[–-]\s*" + DAY, low)       # "13–14 December 2026"
    if rng:
        month, year = MONTHS[rng.group(3)], int(rng.group(4))
        try:
            return date(year, month, int(rng.group(1))).isoformat(), \
                date(year, month, int(rng.group(2))).isoformat()
        except ValueError:
            return None
    found = list(re.finditer(DAY, low))
    if not found:
        return None
    try:
        days = [date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))) for m in found]
    except ValueError:
        return None
    when = line[found[-1].end():]
    if len(days) > 1 and days[-1] > days[0] and not re.search(r"\d\s*(am|pm)", when, re.I):
        return days[0].isoformat(), days[-1].isoformat()
    # one day, or an overnight show ("31 December 2026 – 1 January 2027, 8.30–3am")
    return days[0].isoformat() + _start_time(when.split(",", 1)[-1]), ""


def _listing(page: str) -> list[dict]:
    out = []
    for block in page.split('<div class="each-activity')[1:]:
        heads = re.findall(r'<div class="each-header">\s*<p>(.*?)</p>', block, re.S)
        link = re.search(r'<a href="(/events/[^"]+)">\s*(.*?)\s*</a>', heads[1] if len(heads) > 1 else "", re.S)
        if len(heads) < 2 or not link:
            continue
        prefix = re.search(r'<span class="prefix">(.*?)</span>', heads[1], re.S)
        suffix = re.search(r'<span class="suffix">(.*?)</span>', heads[1], re.S)
        img = re.search(r'<img class="[^"]*" src="([^"]+)"', block)
        title = _clean(link.group(2))
        if prefix and _clean(prefix.group(1)):
            title = f"{_clean(prefix.group(1))} {title}"
        out.append({"date_line": _clean(heads[0]), "url": urljoin(BASE, link.group(1)), "title": title,
                    "suffix": _clean(suffix.group(1)) if suffix else "",
                    "image": img.group(1) if img else ""})
    return out


def _event_page(page: str) -> tuple[list[str], str]:
    artists = [re.split(r"\s+[–—]\s+", _clean(a))[0] for a in re.findall(       # drop "– released on ..."
        r'<div class="event-detail-each-artist[^"]*">\s*<h1>(.*?)</h1>', page, re.S)]
    intro = re.search(r'<div class="event-detail-intro-container">(.*?)</div>', page, re.S)
    return [a for a in artists if a], _short(intro.group(1) if intro else "")


def _billing(title: str) -> list[str]:
    """Acts named in a title billing: 'A + B', '... – A / B / C', '...: w/ A + B'."""
    title = re.sub(r"\([^)]*\)", "", title.rsplit(":", 1)[-1])
    for part in re.split(r"\s+[–—-]\s+", title):
        if " + " in part or " / " in part:
            part = re.sub(r"^\s*(w/|with)\s+", "", part, flags=re.I)
            names = [n.strip(" '\"“”") for n in re.split(r"\s+[+/]\s+", part)]
            return [n for n in names if n and len(n.split()) <= 5]
    return []


def read(url, fetch):
    items = []
    for n in range(1, MAX_PAGES + 1):
        try:
            page, _ = fetch(BASE if n == 1 else f"{BASE}?page={n}")
        except urllib.error.HTTPError as e:
            if e.code == 404 and n > 1:                  # past the last page
                break
            raise
        found = _listing(page)
        if not found:
            break
        items += found
        if f'href="?page={n + 1}"' not in page:
            break
        time.sleep(0.3)

    info: dict[str, tuple[list[str], str]] = {}
    for link in dict.fromkeys(i["url"] for i in items):
        if len(info) >= MAX_DETAILS:
            break
        time.sleep(0.3)
        try:
            info[link] = _event_page(fetch(link)[0])
        except Exception:
            info[link] = ([], "")

    events = []
    for it in items:
        when = _dates(it["date_line"])
        if not when:
            continue
        artists, text = info.get(it["url"], ([], ""))
        merged: dict[str, str] = {}
        for n in artists + _billing(it["title"]):
            merged.setdefault(n.lower(), n)
        artists = list(merged.values())
        if it["suffix"]:
            text = f"With {it['suffix']}. {text}".strip()
        events.append({"title": it["title"], "start": when[0], "end": when[1] or None,
                       "url": it["url"], "venue": "Cafe OTO", "image": it["image"],
                       "performers": artists, "details": text})
    return events
