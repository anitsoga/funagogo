"""The Cause (supportthecause.co.uk/whats-on), Canning Town.

The What's On page is a Squarespace accordion: each item is titled "27.12 DRAKE NIGHT"
(day.month, no year) and opens to a ticket link (Resident Advisor) and the line-up, one act
per line. Tickets are linked, not fetched.

    [[place]]
    name   = "The Cause"
    scan   = "https://supportthecause.co.uk/whats-on"
    reader = "thecause"
"""
from __future__ import annotations

import html
import re
from datetime import date

SKIP = re.compile(r"^(?:room\b.*|.*:$|tickets?\b.*|artists|line-?up(?: tba| tbc)?|more info.*|\?+|tba|tbc|&? ?many more.*|\+ ?more)$", re.I)


def _lines(fragment: str) -> list[str]:
    fragment = re.sub(r"<br\s*/?>|</p>|</li>", "\n", fragment)
    text = html.unescape(re.sub(r"<[^>]+>", " ", fragment))
    out = []
    for line in text.split("\n"):
        for part in re.split(r"\s+•\s+", line):
            part = re.sub(r"\s+", " ", part).strip()
            if part and not SKIP.match(part) and len(part) <= 60:
                out.append(part)
    return out


def read(url, fetch):
    page, _ = fetch(url)
    today = date.today()
    events = []
    items = re.findall(r'<span class="accordion-item__title">(.*?)</span>(.*?)(?=<li class="accordion-item"|</ul>)',
                       page, re.S)
    if not items:
        raise RuntimeError("no listings found on The Cause's What's On page (changed?)")
    for raw_title, body in items:
        title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
        m = re.match(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\s+(.*)", title)
        if not m:
            continue
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        year += 2000 if year < 100 else 0
        try:
            when = date(year, month, day)
            if not m.group(3) and when < today and (today - when).days > 60:
                when = date(year + 1, month, day)        # "05.01" seen in December is next January
        except ValueError:
            continue
        desc = re.search(r'data-sqsp-accordion-block-item-description[^>]*>(.*)', body, re.S)
        link = re.search(r'href="(https?://[^"]+)"', body)
        events.append({
            "title": m.group(4).strip(),
            "start": when.isoformat(),
            "url": html.unescape(link.group(1)) if link else url,
            "venue": "The Cause",
            "performers": _lines(desc.group(1)) if desc else [],
        })
    return events
