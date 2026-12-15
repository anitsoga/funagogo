"""Shared helpers for theatre readers (Almeida, Hampstead Theatre).

The Theatre page has no musicals and no shouty plays. Blood and violence are fine. A play
counts as shouty when its own description or content warnings use words like "raging",
"ferocious", "screaming" or "explosive". It's a word list, so titles it misses can be hidden
by name with `skip` in sources/theatre.toml.
"""
from __future__ import annotations

import html
import re
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

MUSICAL = re.compile(r"(?i)\bmusical\b|music and lyrics|book and lyrics|\bmusic by\b")


def page_text(page: str) -> str:
    """HTML -> one line of text, with ' | ' between elements."""
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<svg.*?</svg>", " ", page)
    t = html.unescape(re.sub(r"<[^>]+>", " | ", t))
    return re.sub(r"(\s*\|\s*)+", " | ", re.sub(r"\s+", " ", t)).strip(" |")


def meta(page: str, name: str) -> str:
    m = re.search(rf'<meta[^>]+(?:name|property)="{re.escape(name)}"[^>]+content="([^"]*)"', page)
    return html.unescape(m.group(1)).strip() if m else ""


SHOUTY = re.compile(r"(?i)\bshout|scream|\byell|raised voices|\braging\b|\brage\b|ferocious|ferocity|furious|"
                    r"explosive|incendiary|in-your-face|confrontational|riotous|full-throttle|blistering")


def shouty_in(text: str) -> str | None:
    """The first 'shouty' word in a play's description or warnings, or None."""
    m = SHOUTY.search(text or "")
    return m.group(0) if m else None


def date_range(text: str, today: date | None = None) -> tuple[str, str] | None:
    """'Tue 10 Nov – Wed 23 Dec 2026', '26 Mar – 1 May 2027', 'Mon 22 Mar - Sat 22 May'
    -> ('2026-11-10', '2026-12-23'). Month-only ranges ('Jun - Jul 2027') -> None."""
    today = today or date.today()
    m = re.search(r"(\d{1,2}) ([A-Za-z]{3})[a-z]*\.?(?: (\d{4}))?\s*[–—-]\s*(?:[A-Za-z]{3}[a-z]* )?"
                  r"(\d{1,2}) ([A-Za-z]{3})[a-z]*\.?(?: (\d{4}))?", text)
    if not m:
        return None
    d1, m1, y1, d2, m2, y2 = m.groups()
    mo1, mo2 = MONTHS.get(m1.lower()), MONTHS.get(m2.lower())
    if not (mo1 and mo2):
        return None
    if y2:
        end_y = int(y2)
    else:                                            # no year: the next time that date comes round
        end_y = today.year + (1 if (mo2, int(d2)) < (today.month, today.day) else 0)
    start_y = int(y1) if y1 else (end_y - 1 if mo1 > mo2 else end_y)
    try:
        return date(start_y, mo1, int(d1)).isoformat(), date(end_y, mo2, int(d2)).isoformat()
    except ValueError:
        return None


def month_range(text: str) -> tuple[str, str, str] | None:
    """Announced but not dated: 'Jun - Jul 2027', 'Dec 2027 - Jan 2028', 'Sep 2027'
    -> ('2027-06-01', '2027-07-31', 'Jun – Jul 2027')."""
    m = re.search(r"\b([A-Za-z]{3})[a-z]*(?: (\d{4}))?(?:\s*[–—-]\s*([A-Za-z]{3})[a-z]*)? (\d{4})\b", text)
    if not m:
        return None
    m1, y1, m2, y2 = m.groups()
    mo1, mo2 = MONTHS.get(m1.lower()), MONTHS.get((m2 or m1).lower())
    if not (mo1 and mo2):
        return None
    end_y = int(y2)
    start_y = int(y1) if y1 else (end_y - 1 if mo1 > mo2 else end_y)
    last = (date(end_y + (mo2 == 12), mo2 % 12 + 1, 1) - date.resolution)
    label = f"{date(start_y, mo1, 1):%b}" + (f" {start_y}" if start_y != end_y else "") + \
            (f" – {last:%b}" if (start_y, mo1) != (end_y, mo2) else "") + f" {end_y}"
    return date(start_y, mo1, 1).isoformat(), last.isoformat(), label


def sale_date(text: str) -> str:
    """'Thu 19 NOV 2026 10:30' -> '2026-11-19T10:30'."""
    m = re.search(r"(\d{1,2}) ([A-Za-z]{3})[A-Za-z]* (\d{4})(?:,? (\d{1,2}):(\d{2}))?", text)
    if not m or not MONTHS.get(m.group(2).lower()):
        return ""
    d = date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
    return f"{d}T{int(m.group(4)):02d}:{m.group(5)}" if m.group(4) else d


SOLD_OUT = re.compile(r"(?i)(?:production|run|show) is (?:now )?sold out|\bnow sold out\b")


BOILERPLATE = re.compile(r"(?i)friend|cookie|newsletter|content warnings|access seats|priority|box office|"
                         r"sign up|basket|membership|book tickets")


def description(text: str) -> str:
    """The first real paragraph: long, not a pull-quote, not booking or site boilerplate."""
    for seg in text.split(" | "):
        seg = seg.strip()
        if len(seg) > 110 and seg[0] not in "‘’“\"'" and not BOILERPLATE.search(seg):
            return seg
    return ""


def reviews(text: str) -> tuple[float | None, str]:
    """'★★★★ | “Powerful” | The Guardian' or '(★★★★★ The Times)' -> (4.5, 'The Guardian ★★★★, ...')."""
    pairs = re.findall(r"(★{1,5}) \| [“\"][^”\"]{1,80}[”\"] \| ([A-Z][^|]{1,40}?) \|", text)
    pairs += re.findall(r"\((?: \| )?(★{1,5}) \|? ?([A-Z][^()|]{1,40}?)(?: \| )?\)", text)
    seen, out = set(), []
    for stars, source in pairs:
        if source not in seen:
            seen.add(source)
            out.append((len(stars), source.strip()))
    if not out:
        return None, ""
    return round(sum(s for s, _ in out) / len(out), 1), ", ".join(f"{src} {'★' * s}" for s, src in out)
