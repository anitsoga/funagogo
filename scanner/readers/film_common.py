"""Shared helpers for the cinema readers (movies page). Not a reader itself.

clean_title() turns a cinema's listing title into the film's own title plus the extras
("+ Q&A", "35mm", "40th Anniversary", "Kino Polonia:", ...), so the same film gets the
same title at every cinema and its review score can be looked up.
"""
from __future__ import annotations

import html
import re
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/London")
DAYS_AHEAD = 14          # only screenings in the next two weeks
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def today() -> date:
    return datetime.now(TZ).date()


def in_window(d: date | str) -> bool:
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    t = today()
    return t <= d <= t + timedelta(days=DAYS_AHEAD)


def day_from_text(text: str) -> date | None:
    """'Sunday 13th December', 'Mon 14 Dec', 'Sunday, 13 December 2026' -> date.
    Without a year, the nearest date that is not more than a week in the past."""
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3})[a-z]*\.?(?:,?\s+(\d{4}))?", text)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    dd, mm = int(m.group(1)), MONTHS[m.group(2).lower()]
    if m.group(3):
        return date(int(m.group(3)), mm, dd)
    t = today()
    for y in (t.year, t.year + 1):
        try:
            d = date(y, mm, dd)
        except ValueError:
            continue
        if d >= t - timedelta(days=7):
            return d
    return None


def time_24h(text: str) -> str | None:
    """'8:05 pm', '20:05', '12:10 PM' -> '20:05'."""
    m = re.search(r"(\d{1,2})[:.](\d{2})\s*([ap]\.?m\.?)?", text, re.I)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    ap = (m.group(3) or "").lower().replace(".", "")
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return f"{h:02d}:{mi:02d}"


def text_of(fragment: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))
    return re.sub(r"\s+", " ", s).strip()


def fetch_bytes(url: str, data: bytes | None = None, headers: dict | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def decode(raw: bytes) -> str:
    """UTF-8, else Windows-1252 (sites that send curly quotes as 0x92 under a latin-1 header)."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


# ---------------------------------------------------------------- titles

_SMALL = {"a", "an", "and", "the", "of", "in", "on", "at", "to", "for", "by", "with", "or",
          "from", "de", "la", "le", "du", "des", "el", "vs", "vs."}
_ROMAN = re.compile(r"^(?=[ivxlcdm]+$)m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$", re.I)


def smart_title(s: str) -> str:
    """'IT'S A WONDERFUL LIFE' -> "It's a Wonderful Life" (only used on all-caps titles)."""
    out, first = [], True
    for tok in re.split(r"(\s+|-|/)", s.lower()):
        if not tok or tok.isspace() or tok in "-/":
            out.append(tok)
            if tok == "/":
                first = True
            continue
        core = tok.strip("\"'([{:!?.,")
        if _ROMAN.match(core) and len(core) > 1:
            w = tok.upper()
        elif not first and core in _SMALL:
            w = tok
        else:
            i = next((k for k, c in enumerate(tok) if c.isalpha()), None)
            w = tok if i is None else tok[:i] + tok[i].upper() + tok[i + 1:]
        out.append(w)
        first = tok.endswith(":")
    return "".join(out)


def _has_lower(s: str) -> bool:
    return any(c.islower() for c in s)


def _is_caps(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 2 and not any(c.islower() for c in letters)


_EXTRA = (r"q\s*(?:&|\+|and)\s*a|intro(?:duction|duced)?\b|discussion|panel|talk|conversation|"
          r"live score|live music|live intro|book launch|director|filmmaker|guests?\b|"
          r"mulled wine|festive|carols|pj party|party\b|crafts|quiz|sing[- ]?a?[- ]?long|"
          r"special event|screening|anniversary|premiere|preview|restoration|resoration|remaster|"
          r"\b4k\b|35mm|70mm|director'?s cut|final cut|extended cut|theatrical cut|uk version|"
          r"version\b|edition\b|festival|re-?release|\d+\s*min")
_EXTRA_RE = re.compile(_EXTRA, re.I)
_PREFIX = re.compile(
    r"^(uk premiere|world premiere|london premiere|european premiere|premiere|preview|"
    r"members'?’?s? screening|relaxed(?: screening)?|dog[- ]friendly screening|"
    r"carers? (?:&|and) bab(?:y|ies)|parent (?:&|and) baby|baby club|watch with baby|"
    r"kids'? club|toddler time|silver screen|classic matinee|seniors'? screening|"
    r"autism[- ]friendly(?: screening)?|subtitled(?: screening)?|hoh|captioned|"
    r"[^:|]{2,40}\b(?:club|retrospective|season|nights?|matinee|screenings?|crafts|series|strand|marathon))"
    r"\s*[:|–]\s+", re.I)


def clean_title(raw: str) -> tuple[str, int | None, list[str], list[str]]:
    """Listing title -> (film title, year or None, notes, tags).

    Notes are the bits taken off ("Q&A", "35mm", "40th Anniversary", "Kino Polonia");
    tags are a small fixed set for the site's filter buttons.
    """
    s = html.unescape(raw or "").replace(" ", " ")
    s = re.sub(r"\s+", " ", s.replace("’", "'")).strip()
    s = re.sub(r"\s+:\s*", ": ", s)                        # "2001 : A Space Odyssey"
    notes: list[str] = []
    year = None

    parts = re.split(r"\s+[•·]\s+", s)                    # "Begotten • 4K Restoration"
    s, notes = parts[0], notes + parts[1:]

    m = re.match(r"^(.{2,60}?)\s+presents:?\s+(.+)$", s, re.I)  # "London Film Week presents X"
    if m:
        notes.append(m.group(1) + " presents")
        s = m.group(2)

    for _ in range(4):                                    # suffixes, outermost first
        before = s
        # brackets / parentheses at the end: years, runtimes, versions, original titles
        m = re.search(r"\s*[\[(]([^\])]+)[\])]\s*$", s)
        if m:
            inner = m.group(1).strip()
            if re.fullmatch(r"(19|20)\d{2}", inner):
                year = int(inner)
                s = s[:m.start()]
            elif m.group(0).lstrip().startswith("[") or _EXTRA_RE.search(inner):
                notes.append(inner)
                s = s[:m.start()]
        # "+ Q&A", "+ Intro", "+ Mulled Wine & Festive Cake"; ALLCAPS+ Mixed (Rio)
        m = re.search(r"\s*\+\s*(.+)$", s)
        if m and (_EXTRA_RE.match(m.group(1)) or (_is_caps(s[:m.start()]) and _has_lower(m.group(1)))):
            notes.append(m.group(1))
            s = s[:m.start()]
        # " - 25th Anniversary", " – Preview", " - London Short Film Festival 2027"
        m = re.search(r"\s+[-–—]\s+([^-–—]+)$", s)
        if m and _EXTRA_RE.search(m.group(1)):
            notes.append(m.group(1))
            s = s[:m.start()]
        # ": Director's Cut", ": Sing Along"
        m = re.search(r":\s+((?:the )?(?:director'?s|final|extended|theatrical|ultimate) cut|"
                      r"sing[- ]?a?[- ]?long|double feature)$", s, re.I)
        if m:
            notes.append(m.group(1))
            s = s[:m.start()]
        # " with Live Score", " with Ian McKellen Q&A" (the last "with" only)
        m = re.search(r"\s+with\s+((?:(?!\swith\s).)+)$", s, re.I)
        if m and _EXTRA_RE.search(m.group(1)):
            notes.append("with " + m.group(1))
            s = s[:m.start()]
        s = s.strip(" -–—:|")
        if s == before:
            break

    m = _PREFIX.match(s)                                  # "Relaxed Screening: X"
    if m:
        notes.append(m.group(1))
        s = s[m.end():]
    # "Esther Anderson Retrospective: A WARM DECEMBER" -> the all-caps part is the film
    segs = re.split(r"\s*(?::|–|—|\s-\s|\|)\s+", s)
    if len(segs) > 1 and _is_caps(segs[-1]) and _has_lower(" ".join(segs[:-1])):
        notes.append(" ".join(segs[:-1]))
        s = segs[-1]
    # "LSFF: Lo-Budget Mayhem" -> a short acronym prefix before mixed-case text
    m = re.match(r"^((?=[A-Z0-9]*[A-Z])[A-Z0-9]{2,6}):\s+(.+)$", s)
    if m and _has_lower(m.group(2)):
        notes.append(m.group(1))
        s = m.group(2)
    if _is_caps(s):
        s = smart_title(s)
    s = re.sub(r"^(?:Disney(?: and | ?& ?| )?Pixar|Disney|Pixar|DreamWorks)'s\s+", "", s)
    s = s.strip(" -–—:|") or text_of(raw)

    tags = []
    joined = " ".join(notes).lower()
    for pat, tag in ((r"35mm", "35mm"), (r"70mm", "70mm"), (r"q\s*(&|\+|and)\s*a", "Q&A"),
                     (r"premiere|preview", "preview")):
        if re.search(pat, joined):
            tags.append(tag)
    notes = [n.strip() for n in notes if n.strip()]
    return s, year, notes, tags


def describe(*bits, synopsis: str = "", notes: list[str] | None = None) -> str:
    """'Edward Yang · 1985 · 120 min. Synopsis' plus notes, for the event's details."""
    head = " · ".join(str(b).strip() for b in bits if b and str(b).strip())
    parts = []
    if notes:
        parts.append(" · ".join(dict.fromkeys(notes)) + ".")
    if head:
        parts.append(head + ".")
    if synopsis:
        parts.append(text_of(synopsis))
    return " ".join(parts)[:900]


def add_rating(ev: dict, title: str, year: int | None, director: str = "", budget=None) -> None:
    """Attach the film's review score to an event, when one is known (or can be looked up)."""
    try:
        from . import film_ratings
        r = film_ratings.rating(title, year, director=director or None, budget=budget)
    except Exception:
        r = None
    if r:
        ev["rating"], ev["rating_source"] = r[0], r[1]
