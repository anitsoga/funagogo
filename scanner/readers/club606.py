"""606 Club, Chelsea (606club.co.uk).

What's On shows one week at a time (/whats-on/?d=YYYY-MM-DD); this reads the next
WEEKS weeks, then each gig's page for the full date, description and headliner (the
club's own "get notified when <artist> plays" link). The club publishes about a month
ahead, plus the odd special further out. "Closed for private event" nights are skipped.

    scan = "https://www.606club.co.uk/whats-on/"
"""
from __future__ import annotations

import html
import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin

BASE = "https://www.606club.co.uk/whats-on/"
WEEKS = 16
MAX_DETAILS = 100
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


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


def _time24(t: str) -> str:
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)", t or "", re.I)
    if not m:
        return ""
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
    return f"T{h:02d}:{m.group(2) or '00'}"


def _listing(page: str, anchor: date) -> list[dict]:
    gigs = []
    for m in re.finditer(r'<a href="(/whats-on/view/[^"]+)" class="banner[^"]*">(.*?)</a>'
                         r'(.*?)<p class="h4">(.*?)</p>', page, re.S):
        banner = _clean(m.group(2))                          # "Mon 14th Dec - 8:00pm"
        d = re.search(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s+([A-Za-z]{3})", banner)
        if not d or d.group(2).lower() not in MONTHS:
            continue
        day, month = int(d.group(1)), MONTHS[d.group(2).lower()]
        when = None
        for year in (anchor.year - 1, anchor.year, anchor.year + 1):
            try:
                c = date(year, month, day)
            except ValueError:
                continue
            if abs((c - anchor).days) <= 10:
                when = c
        img = re.search(r'<img src="([^"]+)"', m.group(3))
        if when:
            gigs.append({"url": urljoin(BASE, m.group(1)), "date": when, "time": _time24(banner),
                         "title": _clean(m.group(4)), "image": img.group(1) if img else ""})
    return gigs


def _gig_page(page: str) -> dict:
    out = {}
    full = re.search(r'<h3 class="shallow">(.*?)</h3>', page, re.S)
    if full:                                              # "Thursday 18th February 2027 - 8:00 pm"
        m = re.search(r"(\d{1,2})\s*(?:st|nd|rd|th)?\s+([A-Za-z]{3})[a-z]*\s+(\d{4})", _clean(full.group(1)))
        if m and m.group(2).lower() in MONTHS:
            try:
                out["date"] = date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
            except ValueError:
                pass
    texts = [_clean(b) for b in re.findall(r'<div class="brick ">(.*?)</div>', page, re.S)]
    out["details"] = _short(next((t for t in texts if len(t) > 40), ""))
    out["performers"] = [_clean(a) for a in re.findall(r"Get notified when <strong>(.*?)</strong>", page, re.S)]
    return out


def read(url, fetch):
    today = date.today()
    gigs = []
    for week in range(WEEKS):
        anchor = today + timedelta(days=7 * week)
        page, _ = fetch(f"{BASE}?d={anchor.isoformat()}")
        gigs += _listing(page, anchor)
        time.sleep(0.3)
    seen, unique = set(), []
    for g in gigs:
        key = (g["url"], g["date"])
        if key not in seen and g["date"] >= today and not re.match(r"closed\b", g["title"], re.I):
            seen.add(key)
            unique.append(g)

    info: dict[str, dict] = {}
    for link in dict.fromkeys(g["url"] for g in unique):
        if len(info) >= MAX_DETAILS:
            break
        try:
            info[link] = _gig_page(fetch(link)[0])
        except Exception:
            info[link] = {}
        time.sleep(0.3)

    events = []
    for g in unique:
        extra = info.get(g["url"], {})
        when = extra.get("date") or g["date"]
        events.append({"title": g["title"], "start": when.isoformat() + g["time"], "url": g["url"],
                       "venue": "606 Club", "image": g["image"],
                       "performers": _performers(g["title"], extra.get("performers", [])),
                       "details": extra.get("details", "")})
    return events


def _performers(title: str, headliners: list[str]) -> list[str]:
    """The club's headliner, plus guests named after 'ft.' in the title ('... ft. A/B')."""
    names = [re.sub(r"^[^:]{0,25}:\s*", "", h) for h in headliners]     # "Lunchtime Special: X" -> "X"
    ft = re.split(r"\s(?:ft\.?|feat\.?|featuring)\s", title, maxsplit=1, flags=re.I)
    if len(ft) == 2:
        guests = [p.strip(" '\"“”‘’") for p in re.split(r"\s*(?:/|,|&|\band\b)\s*", ft[1])]
        guests = [p for p in guests if p and len(p.split()) <= 4]
        if guests:
            names = [n for n in names if not re.search(r"['\"“”‘’]", n)] + guests
    return list(dict.fromkeys(n for n in names if n))
