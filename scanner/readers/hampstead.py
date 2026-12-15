"""Hampstead Theatre (hampsteadtheatre.com): every production with dates, minus musicals
and shouty plays (see _theatre.py).

The what's-on page links to one page per production. Each has its dates in the booking
dialog ("Close dialog | Title | 26 Mar – 1 May 2027"), writer and director in the header,
and its own content warnings ("Thematic: ...").
"""
from __future__ import annotations

import re
import time

from ._theatre import MUSICAL, SOLD_OUT, date_range, description, meta, page_text, reviews, sale_date, shouty_in


def read(url, fetch):
    listing, _ = fetch(url)
    links = list(dict.fromkeys(re.findall(r'href="(https://www\.hampsteadtheatre\.com/production/[a-z0-9-]+/)"',
                                          listing)))
    out = []
    for link in links:
        try:
            page, _ = fetch(link)
        except Exception:
            continue
        time.sleep(0.3)
        text = page_text(page)
        title = re.search(r"<title>([^<]+)</title>", page)
        if not title:
            continue
        title = page_text(title.group(1)).replace(" - Hampstead Theatre", "").strip()
        dialog = re.search(rf"Close dialog \| {re.escape(title)} \| ([^|]+) \|", text)
        when = date_range(dialog.group(1)) if dialog else None
        if not when:
            continue
        by = re.search(rf"\| {re.escape(title)} \| BY \| ([^|]+) \| Directed By \| ([^|]+) \|", text, re.I)
        byline = f"By {by.group(1).title()}, directed by {by.group(2).title()}." if by else ""
        warn = re.search(r"Thematic: \|(.*?)(?:\| Please note|$)", text)
        about = meta(page, "og:description") or description(text)
        if MUSICAL.search(" ".join([title, about])):
            continue
        blurb = text[max(text.find(about), 0):][:1500] if about else ""
        if shouty_in(" ".join([warn.group(1) if warn else "", blurb])):
            continue
        rating, source = reviews(text)
        general = sale_date(next(iter(re.findall(r"General on-sale:? \|? ?([^|]+)", text)), ""))
        priority = sorted(filter(None, (sale_date(x) for x in re.findall(r"Priority on-sale:? \|? ?([^|]+)", text))))
        booking = {"status": "sold_out" if SOLD_OUT.search(text) else "booking",
                   **({"general": general} if general else {}),
                   **({"priority": priority[0]} if priority else {})}
        out.append({
            "title": title, "start": when[0], "end": when[1], "url": link, "venue": "Hampstead Theatre",
            "booking": booking,
            "details": " ".join(x for x in (byline, about) if x),
            **({"rating": rating, "rating_source": source} if rating else {}),
        })
    return out
