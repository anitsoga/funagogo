#!/usr/bin/env python3
"""Build the website in site/ from your lists (sources/), the scan results (data/<page>.json)
and your taste (data/artists.json, data/enrich.json). Only what you'd like makes it onto a page.

Usage:  python3 scanner/build.py      then open site/index.html in a browser.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
import tomllib
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import genres  # noqa: E402
import taste  # noqa: E402
from taste import norm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CONFIG = tomllib.loads((ROOT / "site.toml").read_text())
TASTE = tomllib.loads((ROOT / "sources" / "taste.toml").read_text())
TZ = ZoneInfo(CONFIG.get("timezone", "Europe/London"))
NEW_DAYS = int(CONFIG.get("new_days", 7))
NOW = datetime.now(TZ)
TODAY = NOW.date()
esc = html.escape

# Short labels for the shelf, and the words for pages that are picked from the others.
SPINES = {"classical": "Classical", "jazz": "Jazz & blues", "nightout": "Night out",
          "greatness": "Greatness", "theatre": "Theatre", "movies": "Movies",
          "gigs": "Other gigs", "new": "New"}
DERIVED = {
    "greatness": ("Guaranteed greatness", "Personal favorites."),
    "new": ("New", "Just announced. Panic accordingly."),
}
MUSIC = ("classical", "jazz", "nightout", "gigs")
ALWAYS_IGNORE = {"various artists", "london", "jazz", "house", "live", "dj", "intro", "unknown artist"}
# Jazz page genre checks (title + description). Electronic nights never count as jazz.
ELECTRONIC = re.compile(
    r"\b(?:dj|djs|dj set|deejay|techno|electronic|electronica|ukg|uk garage|garage|jungle|dnb|d&b"
    r"|drum (?:&|and|n) bass|bass music|breakbeat|breaks|rave|club night|club favourites|dancefloor"
    r"|amapiano|afrobeats|afro[- ]?house|afro[- ]?tech|deep house|soulful house|tech house|house music"
    r"|house (?:gems|party|night|classics|dj)|edm|trance|disco|grime|dubstep)\b", re.I)
JAZZY = re.compile(
    r"\b(?:jazz|blues|bebop|be-bop|swing|big band|bossa|hard bop|improvis\w*|trio|quartet|quintet|sextet"
    r"|septet|nonet|saxophon\w*|sax|trumpet\w*|trombon\w*|double bass|upright bass|hammond|boogie)\b", re.I)


JAZZ_WORD = re.compile(r"\b(?:jazz|blues|bebop|be-bop|swing|big band|bossa|hard bop|boogie)", re.I)
NOT_JAZZ = re.compile(
    r"\b(?:rap|rapper|hip[- ]?hop|grime|drill|latin|salsa|reggaeton|cumbia|bachata|dub|reggae|dancehall"
    r"|lovers rock|ska|afrobeats?|r&b|rnb|pop|rock|indie|folk|country|punk|metal|gospel|motown|soul|funk)", re.I)


def tagline(ev: dict) -> str:
    """Title + the opening line of the blurb, where venues say what genre it is."""
    d = ev.get("details", "")
    first = d.split(". ", 1)[0] if ". " in d[:160] else d[:100]
    text = ev["title"] + " " + first
    return re.sub(r"jazz\s*caf[eé]|ronnie scott'?s|pizza ?express (?:jazz club|live)", " ", text, flags=re.I)


def is_electronic(ev: dict) -> bool:
    text = " ".join([ev.get("details", ""), *ev.get("performers", [])])
    return bool(ELECTRONIC.search(ev["title"])) or len({m.lower() for m in ELECTRONIC.findall(text)}) >= 2


def jazz_ok(ev: dict, mixed: bool, tribute: bool = False) -> bool:
    """Only jazz and blues. Mixed venues must say so in the tagline; jazz rooms are trusted unless
    their tagline names another genre. A tribute to one of your legends counts as jazz."""
    if is_electronic(ev) or (mixed and ELECTRONIC.search(ev.get("details", ""))):
        return False
    if tribute:
        return True
    tag = tagline(ev)
    if JAZZ_WORD.search(tag):
        return True
    return not mixed and not NOT_JAZZ.search(tag)


def jazz_route(ev: dict, fan: dict | None, legend: dict | None) -> str:
    """Which page a gig found at a jazz venue belongs on: the artist's Deezer genre first,
    then the venue's own description."""
    if ELECTRONIC.search(ev["title"]):              # "DJ set", "club night" in the title itself
        return "nightout"
    if legend:
        return "jazz"
    g = genres.genre(fan["name"], PINNED) if fan else None
    if g in ("jazz", "blues"):
        return "jazz"
    if g == "electronic":
        return "nightout"
    if g:
        return "gigs"
    if is_electronic(ev):
        return "nightout"
    return "jazz" if jazz_ok(ev, ev.get("mixed", False)) else ("gigs" if fan else "drop")


MOVIE_BAR = float(CONFIG.get("film_rating_bar", 4.0))      # mainstream films need this /5
MOVIE_FLOOR = float(CONFIG.get("film_rating_floor", 3.5))  # even at your cinemas, skip films rated below this


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(s).lower()).strip("-")


def day(iso: str) -> date:
    return date.fromisoformat(iso[:10])


# ---------------------------------------------------------------- taste matching

class Fans:
    """Artists you listen to (Spotify, your lists, similar ones), found in event text."""

    SPLIT = re.compile(r"\s*(?:[:\-–—+,/|()\[\]•·!]|\band\b|\bwith\b|\bfeat\.?|\bft\.?|\bb2b\b|\bx\b|\bvs\.?"
                       r"|\bpresents?\b|\blive\b|\bdj set\b|\bplays\b|\bsupport\b|\bguests?\b|\ball night long\b)\s*", re.I)

    def __init__(self, artists: list[dict]):
        self.phrases, self.words = [], {}
        for a in artists:
            n = norm(a["name"]).lower()
            if len(n) < 2 or n in ALWAYS_IGNORE:
                continue
            if " " in n:
                self.phrases.append((a, re.compile(rf"(?<!\w){re.escape(n)}(?!\w)")))
            elif a["score"] > self.words.get(n, {"score": -1})["score"]:
                self.words[n] = a       # one-word names must be a whole billed act

    def match(self, texts: list[str]) -> dict | None:
        texts = [norm(t).lower() for t in texts if t]
        found = [a for a, p in self.phrases if any(p.search(t) for t in texts)]
        acts = {s.strip() for t in texts for s in self.SPLIT.split(t)}
        found += [self.words[s] for s in acts if s in self.words]
        if not found:
            return None
        a = max(found, key=lambda a: a["score"])
        tier = "similar" if a.get("source") == "similar" else ("top" if a["score"] >= 2.0 else "listen")
        return {"name": a["name"], "why": a.get("why", ""), "tier": tier, "score": a["score"],
                "source": a.get("source", "")}


LEGENDS = None   # set in main(): the jazz legends list from taste.toml
PINNED = TASTE.get("deezer_ids", {})
TRIBUTE = re.compile(r"(?i:celebrat\w*|tribute to|music of|songs of|mind of|honou?ring|remembering|centenary of|"
                     r"anniversary of)\s+((?:[A-Z][\w'’.\-]*\s?){1,4})")


class Composers:
    def __init__(self, composers: list[dict]):
        self.items = [(c, re.compile(r"(?<!\w)(?:" + "|".join(re.escape(s) for s in c["spellings"]) + r")(?!\w)"))
                      for c in composers]

    def match(self, texts: list[str]) -> list[dict]:
        t = norm(" | ".join(x for x in texts if x)).lower()
        return [c for c, p in self.items if p.search(t)]


# ---------------------------------------------------------------- loading

def load_page(page: str) -> dict:
    cfg = tomllib.loads((ROOT / "sources" / f"{page}.toml").read_text())
    data_file = ROOT / "data" / f"{page}.json"
    data = json.loads(data_file.read_text()) if data_file.exists() else {}
    scanned = data.get("sources", {})
    events: dict[tuple, dict] = {}
    statuses = []
    for place in cfg.get("place", []):
        place.setdefault("tags", [])
        urls = place.get("scan") or []
        for url in [urls] if isinstance(urls, str) else urls:
            src = scanned.get(url)
            statuses.append(src or {"place": place["name"], "url": url, "status": "pending", "events": []})
            for ev in (src or {}).get("events", []):
                if day(ev.get("end") or ev["start"]) < TODAY:
                    continue
                key = (slug(ev["title"]), ev["start"][:16])
                if key in events:
                    continue
                events[key] = {**ev, "page": page, "place": place["name"], "area": place.get("area", ""),
                               "listing": bool(place.get("listing")), "mixed": bool(place.get("mixed")),
                               "place_tags": place["tags"]}
    for ev in cfg.get("event", []):                       # curated entries (theatre)
        start = str(ev.get("start") or TODAY.isoformat())
        end = str(ev.get("end") or "")
        if end and day(end) < TODAY:
            continue
        events[(slug(ev["title"]), "curated")] = {
            **ev, "page": page, "start": start, "end": end, "all_day": "T" not in start,
            "place": ev.get("venue", ""), "area": "", "listing": False, "place_tags": [],
            "first_seen": f"{ev['added']}T00:00" if ev.get("added") else None, "curated": True}
    section = cfg.get("section", {})
    return {"slug": page, "title": section.get("title", page.title()), "intro": section.get("intro", ""),
            "skip": {slug(t) for t in section.get("skip", [])},
            "events": list(events.values()), "statuses": statuses, "scanned_at": data.get("scanned_at", ""),
            "raw": data}


# ---------------------------------------------------------------- picking

def sticker(text: str, kind: str, why: str = "") -> dict:
    return {"text": text, "kind": kind, "why": why}


SOURCE_WHY = {"spotify": "in your Spotify", "apple": "in your Apple Music"}


def fan_sticker(fan: dict) -> dict:
    """'in your Spotify' / 'in your Apple Music' / 'similar to X': no play counts or rankings."""
    why = fan["why"] if fan.get("source") == "similar" else SOURCE_WHY.get(fan.get("source", ""), "")
    return sticker(f"♫ {fan['name']}", fan["tier"], why)


# Cello works, for the Classical filters: a concerto in the programme, or a sonata (or a
# cello-and-piano recital, which is what Wigmore Hall bills as "X cello; Y piano")
CELLO = {
    "cello-concerto": ("Cello concerto", re.compile(
        r"(?i)\b(?:violon)?cello concerto|concerto for (?:violin,? (?:and )?)?(?:violon)?cello|"
        r"double concerto[^.;|]{0,40}cello|concerto pour violoncelle|cellokonzert")),
    "cello-sonata": ("Cello sonata", re.compile(
        r"(?i)\b(?:violon)?cello sonatas?|sonatas? for (?:violon)?cello|sonata for piano and cello|"
        r"arpeggione|sonate pour violoncelle|^[^;|]+ cello; [^;|]+ piano$|^[^;|]+ piano; [^;|]+ cello$")),
}


def booking_of(ev: dict) -> dict:
    """Ticket status for a play: from the theatre's page, or from sources/theatre.toml
    (sold_out = true, on_sale = "2027-01-20T10:00")."""
    b = dict(ev.get("booking") or {})
    if ev.get("sold_out"):
        b["status"] = "sold_out"
    if ev.get("on_sale"):
        b["general"] = str(ev["on_sale"])
    return b


def booking_sticker(b: dict) -> tuple[dict | None, list[str]]:
    """'Sold out', 'On sale Thu 19 Nov, 10:30', 'Tickets on sale Spring 2027' or 'Booking now'."""
    now = datetime.now(TZ).strftime("%Y-%m-%dT%H:%M")
    if b.get("status") == "sold_out":
        return sticker("Sold out · try returns", "soldout"), ["soldout"]
    general, priority = b.get("general", ""), b.get("priority", "")
    if general and general > now:
        g = datetime.fromisoformat(general)
        why = f"members from {datetime.fromisoformat(priority):%a %-d %b}" if priority and priority > now else ""
        when = f"{g:%a %-d %b}" + (f", {g:%H:%M}" if "T" in general else "")
        return sticker(f"On sale {when}", "ahead", why), ["ahead"]
    if b.get("status") == "announced":
        return sticker(b.get("note") or "Tickets not on sale yet", "ahead"), ["ahead"]
    if b.get("status") == "booking" or general:
        return sticker("Booking now", "booking"), []
    return None, []


def cello_works(ev: dict) -> list[str]:
    texts = [ev["title"].strip(), ev.get("details", "")]
    return [k for k, (_, rx) in CELLO.items() if any(rx.search(t) for t in texts)]


def stars(rating: float) -> str:
    full = int(rating + 0.25)
    return "★" * full + ("½" if 0.25 <= rating - int(rating) < 0.75 and full == int(rating) else "")


def pick(page: dict, fans: Fans, composers: Composers, enrich: dict) -> list[dict]:
    """The events on this page you'd like, each with a score, stickers and filter keys."""
    picked = []
    for ev in page["events"]:
        names = [ev["title"], *ev.get("performers", [])]
        st, keys, score, great = [], [], 0.0, False
        if page["slug"] == "classical":
            comps = composers.match([ev["title"], ev.get("details", ""), *ev.get("performers", [])])
            fan = fans.match(names)
            if fan and fan["tier"] == "similar":
                fan = None
            score = sum(c["score"] for c in comps[:3]) + (fan["score"] if fan else 0)
            cello = cello_works(ev)
            great = score >= 4
            if cello and score <= 0:
                score = 1.0                       # a cello concerto or sonata is enough on its own
            st = ([sticker(f"♪ {c['name']}", "composer", "in your Spotify" if c["why"] else "") for c in comps]
                  + [sticker(CELLO[k][0], "cello") for k in cello] + ([fan_sticker(fan)] if fan else []))
            keys = [slug(c["name"]) for c in comps] + cello + (["fan"] if fan else [])
        elif page["slug"] in ("jazz", "nightout", "gigs"):
            fan = fans.match(names)
            legend = None
            if page["slug"] == "jazz":
                tributes = TRIBUTE.findall(ev.get("details", "")[:240])
                legend = LEGENDS.match([ev["title"], *ev.get("performers", []), *tributes])
                dest = jazz_route(ev, fan, legend)
                if dest != "jazz":
                    if fan:   # not jazz: electronic -> Night out, anything else -> Other gigs
                        picked.append({**ev, "page": dest, "kind": "event", "score": fan["score"],
                                       "stickers": [fan_sticker(fan)], "keys": [fan["tier"]],
                                       "great": fan["tier"] == "top", "new": is_new(ev), "reroute": True})
                    continue
            if fan:
                score, st, keys = fan["score"], [fan_sticker(fan)], [fan["tier"]]
                great = fan["tier"] == "top"
            elif page["slug"] == "jazz":
                # the legend must be the act, or the subject of a tribute — not a name-drop
                if legend:
                    score, keys = 1.0, ["big"]
                    st = [sticker("★ Big name", "big")]
        elif page["slug"] == "theatre":
            if "musical" in [t.lower() for t in ev.get("tags", [])] or slug(ev["title"]) in page.get("skip", ()):
                continue
            r = ev.get("rating")
            score = (r or 3.5) + (1 if ev.get("must_see") else 0)
            if r:
                st.append(sticker(f"{stars(r)} {r:g}/5", "rating", ev.get("rating_source", "")))
            if ev.get("must_see"):
                st.insert(0, sticker("Must see", "must"))
            great = bool(ev.get("must_see")) or (r or 0) >= 4.6
            keys = ["must"] if ev.get("must_see") else []
            ticket, ticket_keys = booking_sticker(booking_of(ev))
            if ticket:
                st.append(ticket)
                keys += ticket_keys
        if score <= 0:
            continue
        picked.append({**ev, "kind": "run" if is_run(ev) else "event", "score": score,
                       "stickers": st, "keys": keys, "great": great, "new": is_new(ev)})
    return picked


def fan_of(item: dict) -> str | None:
    return next((s["text"] for s in item.get("stickers", []) if s["kind"] in ("top", "listen", "similar")), None)


def night_keys(item: dict) -> list[tuple]:
    """Ways to recognise the same night: same title, same act, or same venue on the same date."""
    d = item["start"][:10]
    venue = slug((item.get("venue") if item.get("listing") else item.get("place")) or "").split("-")[0]
    keys = [(slug(item["title"]), d)]
    if fan_of(item):
        keys.append((fan_of(item), d))
    if venue:
        keys.append(("@" + venue, d))
    return keys


def acts_of(ev: dict) -> list[str]:
    acts = list(ev.get("performers", []))
    first = Fans.SPLIT.split(ev["title"])[0].strip()
    return acts + ([first] if first else [])


def is_run(ev: dict) -> bool:
    return bool(ev.get("end")) and (day(ev["end"]) - day(ev["start"])).days >= 3


def is_new(ev: dict) -> bool:
    seen = ev.get("first_seen")
    return bool(seen) and datetime.fromisoformat(seen).replace(tzinfo=None) >= NOW.replace(tzinfo=None) - timedelta(days=NEW_DAYS)


def pick_movies(page: dict, enrich: dict) -> list[dict]:
    """Screenings grouped into films: all films at your cinemas, mainstream ones only if great."""
    films: dict[str, dict] = {}
    ratings = enrich.get("films", {})
    for ev in page["events"]:
        key = slug(ev["title"])
        f = films.setdefault(key, {"title": ev["title"], "kind": "film", "page": "movies", "screenings": [],
                                   "details": ev.get("details", ""), "url": ev.get("url", ""), "repertory": False,
                                   "first_seen": ev.get("first_seen"), "cast": ev.get("cast", [])})
        f["screenings"].append({"place": ev["place"], "start": ev["start"], "all_day": ev.get("all_day"),
                                "url": ev.get("url", "")})
        f["repertory"] |= "repertory" in ev["place_tags"]
        if ev.get("rating") is not None and "rating" not in f:
            f["rating"], f["rating_source"] = ev["rating"], ev.get("rating_source", "")
        if ev.get("first_seen") and (not f["first_seen"] or ev["first_seen"] < f["first_seen"]):
            f["first_seen"] = ev["first_seen"]
    out = []
    for key, f in films.items():
        r = ratings.get(key)
        if r and "rating" not in f:
            f["rating"], f["rating_source"], f["rating_url"] = r[0], r[1], r[2] if len(r) > 2 else ""
        rating = f.get("rating")
        if not f["repertory"] and (rating or 0) < MOVIE_BAR:
            continue
        if rating is not None and rating < MOVIE_FLOOR:
            continue
        f["screenings"].sort(key=lambda s: s["start"])
        f["start"] = f["screenings"][0]["start"]
        f["score"] = rating or 3.0
        f["great"] = (rating or 0) >= 4.5
        f["new"] = is_new(f)
        f["stickers"] = ([sticker(f"{stars(rating)} {rating:g}/5", "rating", f.get("rating_source", ""))] if rating else [])
        f["keys"] = ["repertory" if f["repertory"] else "release"]
        out.append(f)
    return out


# ---------------------------------------------------------------- HTML pieces

def fmt_when(ev: dict) -> str:
    d = day(ev["start"])
    t = "" if ev.get("all_day") else f" · {ev['start'][11:16]}"
    return f"{d:%a %-d %b}{t}"


def stickers_html(item: dict) -> str:
    out = []
    for s in item.get("stickers", []):
        out.append(f'<span class="sticker {s["kind"]}">{esc(s["text"])}</span>')
        if s["why"] and s["why"] != "on your list":
            out.append(f'<span class="why">{esc(s["why"])}</span>')
    if item.get("new"):
        out.append('<span class="sticker new">New</span>')
    return f'<p class="stickers">{"".join(out)}</p>' if out else ""


def title_html(item: dict) -> str:
    t = esc(item["title"])
    return f'<a href="{esc(item["url"])}" rel="noopener">{t}</a>' if item.get("url") else t


def where(item: dict) -> str:
    if item.get("listing") and item.get("venue"):
        return f'{item["venue"]} · via {item["place"]}'
    return " · ".join(x for x in [item.get("place", ""), item.get("area", "")] if x)


def card(item: dict) -> str:
    keys = " ".join(item.get("keys", [])) + (" new" if item.get("new") else "")
    attrs = f'data-keys="{esc(keys.strip())}"'
    details = item.get("details", "")
    details_html = (f'<p class="details">{esc(details[:240])}{"…" if len(details) > 240 else ""}</p>'
                    if details and item["page"] in ("classical", "theatre", "movies") else "")
    if item["kind"] == "film":
        times = "".join(
            f'<li><b>{esc(place)}</b> ' + " · ".join(
                f'<a href="{esc(s["url"])}" rel="noopener">{day(s["start"]):%a %-d}{"" if s.get("all_day") else " " + s["start"][11:16]}</a>'
                if s.get("url") else f'{day(s["start"]):%a %-d}' for s in shows[:4]) + "</li>"
            for place, shows in group_by_place(item["screenings"]).items())
        return f"""
<li class="card film" {attrs}>
  <div class="reel" aria-hidden="true"></div>
  <div class="body">
    <h3>{title_html(item)}</h3>
    {stickers_html(item)}{details_html}
    <ul class="times">{times}</ul>
  </div>
</li>"""
    if item["kind"] == "run":
        end = day(item["end"])
        running = day(item["start"]) <= TODAY
        when = f"Now on · until {end:%a %-d %b}" if running else f"From {day(item['start']):%a %-d %b} · until {end:%-d %b}"
        stub = f"<span>until</span><b>{end.day}</b><span>{end:%b}</span>"
        months = (item.get("booking") or {}).get("dates")
        if months:                                   # announced by month only
            start = day(item["start"])
            when = f"{months} · exact dates to come"
            stub = f"<span>from</span><b>{start:%b}</b><span>{start:%Y}</span>"
        cast = f'<p class="cast">With {esc(", ".join(item["cast"]))}</p>' if item.get("cast") else ""
        return f"""
<li class="card ticket" {attrs}>
  <div class="stub" aria-hidden="true">{stub}</div>
  <div class="body">
    <p class="when">{esc(when)}</p>
    <h3>{title_html(item)}</h3>
    <p class="where">{esc(where(item))}</p>{cast}
    {stickers_html(item)}{details_html}
  </div>
</li>"""
    d = day(item["start"])
    return f"""
<li class="card ev" {attrs}>
  <div class="disc" aria-hidden="true"><div class="label"><b>{d.day}</b><span>{d:%b}</span></div></div>
  <div class="body">
    <p class="when">{esc(fmt_when(item))}</p>
    <h3>{title_html(item)}</h3>
    <p class="where">{esc(where(item))}</p>
    {stickers_html(item)}{details_html}
  </div>
</li>"""


def group_by_place(screenings: list[dict]) -> dict[str, list]:
    out: dict[str, list] = {}
    for s in screenings:
        out.setdefault(s["place"], []).append(s)
    return out


def item_list(items: list[dict], by_month: bool = True) -> str:
    if not by_month:
        return f'<div class="group"><ul class="cards">{"".join(card(i) for i in items)}</ul></div>'
    months: dict[str, list] = {}
    for i in items:
        label = "Now on" if i["kind"] == "run" and day(i["start"]) <= TODAY else day(i["start"]).strftime("%B %Y")
        months.setdefault(label, []).append(i)
    return "".join(f'<div class="group"><h3 class="month">{m}</h3><ul class="cards">{"".join(card(i) for i in its)}</ul></div>'
                   for m, its in months.items())


def chips(items: list[dict]) -> str:
    labels = {"fan": "♫ Performers you listen to", "top": "♫ Your favourites", "listen": "♫ You listen to", "similar": "≈ Similar to yours",
              "big": "★ Big names", "must": "Must see", "new": "New", "repertory": "Your cinemas",
              "release": "New releases", "ahead": "🎟 Book ahead", "soldout": "Sold out",
              **{k: label for k, (label, _) in CELLO.items()}}
    counts = Counter(k for i in items for k in i.get("keys", []) + (["new"] if i.get("new") else []))
    for i in items:                                      # composer chips use the composer's name
        for s in i.get("stickers", []):
            if s["kind"] == "composer":
                labels.setdefault(slug(s["text"][2:]), s["text"])
    if len(counts) < 2:
        return ""
    out = ['<button class="chip" data-filter="all" aria-pressed="true">All</button>']
    out += [f'<button class="chip" data-filter="{esc(k)}" aria-pressed="false">{esc(labels.get(k, k))}</button>'
            for k, _ in counts.most_common()]
    return f'<nav class="chips" aria-label="Filter">{"".join(out)}</nav>'


EMPTY = {
    "classical": "No concerts with your composers found yet. They appear here as the venues are checked.",
    "jazz": "No gigs by your artists yet. Connect Spotify and they'll show up here.",
    "nightout": "No nights with your DJs yet. Connect Spotify for many more matches.",
    "gigs": "Nothing yet. Once Spotify is connected, gigs by everyone you listen to land here.",
    "theatre": "No plays picked yet.",
    "movies": "No films yet.",
    "greatness": "Nothing certain yet. Connect Spotify and this fills with sure things.",
    "new": "Nothing new this week.",
}


def status_block(page: dict, picked: int, taste_info: dict) -> str:
    label = {"ok": "✓", "empty": "nothing found", "error": "couldn't load (last results kept)", "pending": "not checked yet"}
    rows = "".join(
        f'<tr class="st-{esc(s["status"])}"><td><a href="{esc(s["url"])}" rel="noopener">{esc(s["place"])}</a></td>'
        f'<td>{len(s.get("events", []))}</td><td>{esc(label.get(s["status"], s["status"]))}</td></tr>'
        for s in page.get("statuses", []))
    if page["slug"] in MUSIC:
        rows += (f'<tr class="st-{"ok" if taste_info["spotify"] else "empty"}"><td>Spotify</td><td></td><td>'
                 f'{"✓ " + taste_info["spotify"] if taste_info["spotify"] else "not connected"}</td></tr>')
        if taste_info.get("apple"):
            rows += f'<tr class="st-ok"><td>Apple Music</td><td></td><td>✓ {esc(taste_info["apple"])}</td></tr>'
    if not rows:
        return ""
    total = sum(len(s.get("events", [])) for s in page.get("statuses", []))
    when = (f' · last check {datetime.fromisoformat(page["scanned_at"]):%-d %b, %H:%M}'
            if page.get("scanned_at") else "")
    return (f'<details class="status"><summary>{picked} picked for you from {total} listings{when}</summary>'
            f'<table><thead><tr><th>Source</th><th>Listings</th><th>Status</th></tr></thead><tbody>{rows}</tbody>'
            f'</table></details>')


def credits_html() -> str:
    f = ROOT / "static" / "photos" / "credits.json"
    if not f.exists():
        return ""
    items = json.loads(f.read_text())
    links = ", ".join(f'<a href="{esc(c["source_url"])}" rel="noopener">{esc(c["photographer"])}</a>' for c in items)
    return f'<p class="credits">Photographs by {links}, used under the Unsplash and Pexels licences.</p>'


def page_html(slug_: str, title: str, body: str, nav_pages: list[str]) -> str:
    site_title = esc(CONFIG.get("title", "funagogo"))
    spines = "".join(
        f'<a class="spine s-{p}" href="{p}.html"{" aria-current=page" if p == slug_ else ""}>{esc(SPINES.get(p, p))}</a>'
        for p in nav_pages)
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{site_title if slug_ == "home" else f"{esc(title)} · {site_title}"}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Shrikhand&family=Fraunces:opsz,wght@9..144,500;9..144,700&family=Courier+Prime:wght@400;700&display=swap">
<link rel="stylesheet" href="style.css">
<link rel="icon" href="favicon.ico" sizes="16x16 32x32 48x48">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="apple-touch-icon.png">
</head>
<body data-theme="{slug_}">
<header class="shelf">
  <div class="wall"><div class="wrap">
    <a class="sign" href="index.html"{" aria-current=page" if slug_ == "home" else ""}>{site_title}</a>
    <nav class="spines" aria-label="Pages">{spines}</nav>
  </div></div>
  <div class="plank" aria-hidden="true"></div>
</header>
<main class="wrap">
{body}
{credits_html()}
</main>
<script src="filter.js"></script>
</body>
</html>
"""


def section_body(slug_: str, title: str, intro: str, items: list[dict], status: str, by_month=True) -> str:
    content = item_list(items, by_month) if items else f'<p class="empty">{EMPTY.get(slug_, "Nothing yet.")}</p>'
    return f"""
<div class="intro"><h1>{esc(title)}</h1><p>{esc(intro)}</p></div>
{chips(items)}
<section class="picks">{content}<p class="empty filtered" hidden>Nothing matches this filter.</p></section>
{status}"""


def home_body(pages: dict[str, dict], picks: dict[str, list]) -> str:
    great = sorted(picks.get("greatness", []), key=lambda i: i["start"])[:6]
    crates = []
    for p in CONFIG["sections"]:
        its = picks.get(p, [])
        top = sorted(its, key=lambda i: -i["score"])[:3]
        lines = "".join(f'<li>{esc(i["title"][:48])}</li>' for i in top)
        n = len(its)
        crates.append(f"""
  <a class="crate s-{p}" href="{p}.html" style="--thumb: url('photos/thumb-{p}.jpg')">
    <span class="sleeve" aria-hidden="true"></span>
    <h2>{esc(pages[p]["title"])}</h2>
    <p class="count">{n} {"pick" if n == 1 else "picks"}</p>
    <ul>{lines}</ul>
  </a>""")
    great_html = (f'<section class="picks"><h2 class="shelf-title">Guaranteed greatness</h2>'
                  f'{item_list(great, by_month=False)}</section>') if great else ""
    return f"""
<div class="intro home"><h1>{esc(CONFIG.get("title", "funagogo"))}</h1><p>{esc(CONFIG.get("tagline", ""))}</p></div>
{great_html}
<h2 class="shelf-title">The shelves</h2>
<div class="crates">{''.join(crates)}</div>"""


# ---------------------------------------------------------------- main

def main() -> None:
    global LEGENDS
    t = taste.load()
    fans = Fans(t.get("artists", []))
    LEGENDS = Fans([{"name": n, "score": 1.0, "source": "legend"} for n in TASTE.get("jazz", {}).get("legends", [])])
    composers = Composers(t.get("composers", []))
    enrich_file = ROOT / "data" / "enrich.json"
    enrich = json.loads(enrich_file.read_text()) if enrich_file.exists() else {}
    spotify_file = ROOT / "data" / "spotify.json"
    spotify = json.loads(spotify_file.read_text()) if spotify_file.exists() else None
    taste_info = {"spotify": (f'{len(spotify["artists"])} artists, updated '
                              f'{datetime.fromisoformat(spotify["fetched_at"]):%-d %b}') if spotify else ""}
    apple_file = ROOT / "data" / "apple_music.json"
    if apple_file.exists():
        apple = json.loads(apple_file.read_text())
        taste_info["apple"] = (f'{len(apple["artists"])} artists from your library, '
                               f'{datetime.fromisoformat(apple["built_at"]):%-d %b}')

    pages: dict[str, dict] = {}
    picks: dict[str, list] = {}
    for p in CONFIG["sections"]:
        if p in DERIVED:
            pages[p] = {"slug": p, "title": DERIVED[p][0], "intro": DERIVED[p][1]}
            continue
        pages[p] = load_page(p)
        picks[p] = pick_movies(pages[p], enrich) if p == "movies" else pick(pages[p], fans, composers, enrich)

    # non-jazz found at jazz venues goes to Night out (electronic) or Other gigs
    moved = [i for i in picks.get("jazz", []) if i.get("reroute")]
    picks["jazz"] = [i for i in picks.get("jazz", []) if not i.get("reroute")]
    for i in moved:
        picks.setdefault(i["page"], []).append(i)
    # gigs at London clubs, electronic gigs, and gigs by your DJs belong on Night out
    clubs = [slug(c) for c in tomllib.loads((ROOT / "sources" / "nightout.toml").read_text())
             .get("section", {}).get("clubs", [])]
    djs = {norm(n).lower() for n in TASTE.get("nightout", {}).get("artists", [])}

    def destination(i: dict, page: str) -> str:
        """Night out = electronic; jazz/blues -> jazz; anything else -> Other gigs.
        The artist's Deezer genre decides; without one, the venue and description do."""
        fan = next((s for s in i.get("stickers", []) if s["kind"] in ("top", "listen", "similar")), None)
        g = genres.genre(fan["text"][2:], PINNED) if fan else None
        if g == "electronic" or ELECTRONIC.search(i["title"]):
            return "nightout"
        if g in ("jazz", "blues"):
            return "jazz"
        if g:
            return "gigs"
        if is_electronic(i):
            return "nightout"
        venue = slug(" ".join([i.get("venue", ""), i.get("place", "")]))
        by_dj = fan and (norm(fan["text"][2:]).lower() in djs or
                         norm(fan["why"].removeprefix("similar to ")).lower() in djs)
        if any(c and c in venue for c in clubs) or by_dj:
            return "nightout"
        return page

    for p in ("nightout", "gigs"):
        stay = []
        for i in picks.get(p, []):
            dest = destination(i, p)
            if dest == p:
                stay.append(i)
            else:
                picks.setdefault(dest, []).append({**i, "page": dest})
        picks[p] = stay
    genres.save()

    # the same night listed twice (the club's own page and a gig guide): keep the club's
    for p in ("jazz", "nightout", "gigs"):
        kept: dict[tuple, dict] = {}
        for i in picks.get(p, []):
            keys = night_keys(i) if p != "jazz" else [(fan_of(i) or slug(i["title"]), i["start"][:10])]
            old = next((kept[k] for k in keys if k in kept), None)
            if old is None or (old.get("listing") and not i.get("listing")):
                for k in (night_keys(old) if old and p != "jazz" else []):
                    kept.pop(k, None)
                for k in keys:
                    kept[k] = i
        picks[p] = list({id(i): i for i in kept.values()}.values())

    # "Other gigs" = gigs not already on a music page
    seen = {k for p in ("classical", "jazz", "nightout") for i in picks.get(p, []) for k in night_keys(i)}
    picks["gigs"] = [i for i in picks.get("gigs", []) if not seen & set(night_keys(i))]
    everything = [i for p, its in picks.items() for i in its]
    # Greatness is gigs only: the surest picks from the music pages, no films or plays
    picks["greatness"] = sorted((i for p in MUSIC for i in picks.get(p, []) if i.get("great")),
                                key=lambda i: i["start"])
    picks["new"] = sorted((i for i in everything if i.get("new")), key=lambda i: i["start"])
    for p in picks:
        if p not in ("greatness", "new", "movies"):
            picks[p].sort(key=lambda i: i["start"])
    picks["movies"].sort(key=lambda i: (-i["score"], i["start"]))

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "data").mkdir(parents=True)
    for f in (ROOT / "static").iterdir():
        if f.is_dir():
            shutil.copytree(f, SITE / f.name)
        else:
            shutil.copy(f, SITE / f.name)
    nav = CONFIG["sections"]
    (SITE / "index.html").write_text(page_html("home", "Home", home_body(pages, picks), nav))
    for p in nav:
        pg = pages[p]
        status = status_block(pg, len(picks[p]), taste_info) if p not in DERIVED else ""
        body = section_body(p, pg["title"], pg["intro"], picks[p], status, by_month=p not in ("movies",))
        (SITE / f"{p}.html").write_text(page_html(p, pg["title"], body, nav))
        if pg.get("raw"):          # published so tomorrow's scan knows what was already seen
            (SITE / "data" / f"{p}.json").write_text(json.dumps(pg["raw"], ensure_ascii=False))
    ratings_cache = ROOT / "data" / "film_ratings.json"        # reused by tomorrow's run on GitHub
    if ratings_cache.exists():
        shutil.copy(ratings_cache, SITE / "data" / "film_ratings.json")
    (SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    summary = ", ".join(f"{p} {len(picks[p])}" for p in nav)
    print(f"Built {len(nav) + 1} pages ({summary}) -> {SITE / 'index.html'}")


if __name__ == "__main__":
    main()
