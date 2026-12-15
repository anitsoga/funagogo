"""Almeida Theatre (almeida.co.uk): every production with dates, minus musicals and
shouty plays (see _theatre.py).

The what's-on page links to one page per production (title, writer/director, date range,
reviews). Content warnings for all productions are on one guide page, fetched once.
Productions without exact dates yet ("Jun - Jul 2027") appear once dates are announced.
"""
from __future__ import annotations

import re
import time

from ._theatre import MUSICAL, date_range, description, meta, page_text, reviews, shouty_in

GUIDE = "https://almeida.co.uk/your-visit/production-content-guide/"
SKIP = re.compile(r"tour|trilogy|out-there|gift|membership")      # tours, bundles, off-site


def _guide(fetch) -> str:
    try:
        return page_text(fetch(GUIDE)[0])
    except Exception:
        return ""


def _warnings(guide: str, title: str) -> str:
    """The guide's text for this production: from its title to the next 'Recommended for'."""
    i = guide.lower().find(f"| {title.lower()} |")
    if i < 0:
        return ""
    rest = guide[i + len(title) + 4:]
    # the next production starts with its title, then "Recommended for" or "Thematic triggers"
    nxt = re.search(r"\| (?!Recommended|Thematic|Technical)[^|]{2,60} \| (?:Recommended for|Thematic triggers)", rest)
    return rest[: nxt.start() if nxt else 900]


def read(url, fetch):
    listing, _ = fetch(url)
    links = list(dict.fromkeys(re.findall(r'class="c-event-card__permalink" href="([^"]+)"', listing)))
    guide = _guide(fetch)
    out = []
    for link in links:
        if SKIP.search(link.rstrip("/").rsplit("/", 1)[-1]):
            continue
        try:
            page, _ = fetch(link)
        except Exception:
            continue
        time.sleep(0.3)
        title = re.search(r'class="c-masthead__title">([^<]+)<', page)
        dates = re.search(r'class="c-event-details__daterange">\s*([^<]+?)\s*<', page)
        if not title or not dates:
            continue
        title = page_text(title.group(1))
        when = date_range(dates.group(1))
        if not when:
            continue                                  # dates not announced yet
        byline = re.search(r'class="c-masthead__subtitle">([^<]+)<', page)
        byline = page_text(byline.group(1)) if byline else ""
        text = page_text(page)
        info = page.split('c-event-details__info', 1)[-1]
        about = meta(page, "og:description") or description(page_text(info))
        if MUSICAL.search(" ".join([byline, about, title])):
            continue
        if shouty_in(" ".join([_warnings(guide, title), page_text(info)[:1500]])):
            continue
        rating, source = reviews(text)
        out.append({
            "title": title, "start": when[0], "end": when[1], "url": link, "venue": "Almeida Theatre",
            "details": " ".join(x for x in (byline + "." if byline else "", about) if x),
            **({"rating": rating, "rating_source": source} if rating else {}),
        })
    return out
