"""Shared helpers for theatre readers (Almeida, Hampstead Theatre).

The Theatre page has no musicals and nothing violent. Theatres publish content warnings, so
those decide: a production is left out when its warnings list violence, weapons, blood and
the like as something *shown*. Mentions ("references to war, suicide and domestic violence")
are fine.
"""
from __future__ import annotations

import html
import re
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

MUSICAL = re.compile(r"(?i)\bmusical\b|music and lyrics|book and lyrics|\bmusic by\b")
VIOLENT = re.compile(r"(?i)violen|\bguns?\b|gunshots?|gunfire|firearms?|weapons?|\bfight|\bblood|\bgore\b|gory|"
                     r"injur|tortur|stabb|shooting|massacre|murder|kill|mutilat|cruelty|assault|beating")
# a warning clause that only *mentions* something: "references to war, death and violence"
REFERENCE = re.compile(r"(?i)\b(?:references?|reference|mentions?|discussions?|allusions?) (?:to|of)\b[^.;:|]*?"
                       r"(?=,? as well as\b|;|\.|\||\bdepict|$)")


def page_text(page: str) -> str:
    """HTML -> one line of text, with ' | ' between elements."""
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<svg.*?</svg>", " ", page)
    t = html.unescape(re.sub(r"<[^>]+>", " | ", t))
    return re.sub(r"(\s*\|\s*)+", " | ", re.sub(r"\s+", " ", t)).strip(" |")


def meta(page: str, name: str) -> str:
    m = re.search(rf'<meta[^>]+(?:name|property)="{re.escape(name)}"[^>]+content="([^"]*)"', page)
    return html.unescape(m.group(1)).strip() if m else ""


def violence_in(warnings: str) -> str | None:
    """The first violent thing a content warning says is shown on stage, or None."""
    shown = REFERENCE.sub(" ", warnings or "")
    m = VIOLENT.search(shown)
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
