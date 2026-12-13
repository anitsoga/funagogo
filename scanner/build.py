#!/usr/bin/env python3
"""Build the website in site/ from sources/*.toml (your lists) and data/*.json (scan results).

Usage:  python3 scanner/build.py      then open site/index.html in a browser.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import tomllib
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CONFIG = tomllib.loads((ROOT / "site.toml").read_text())
TZ = ZoneInfo(CONFIG.get("timezone", "Europe/London"))
NEW_DAYS = int(CONFIG.get("new_days", 7))
NOW = datetime.now(TZ)
TODAY = NOW.date()
esc = html.escape


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.replace("&", " and ").replace("’", "'")).strip()


# Artist names too generic to match safely; add your own under [follow] ignore = [...]
ALWAYS_IGNORE = {"various artists", "london", "jazz", "house", "live", "dj", "intro", "unknown artist"}


class Fans:
    """Artists you listen to (Spotify, plus any [follow] artists lists) and finding them in event text."""

    def __init__(self):
        spotify_file = ROOT / "data" / "spotify.json"
        self.spotify = json.loads(spotify_file.read_text()) if spotify_file.exists() else None
        artists = {a["name"]: dict(a) for a in (self.spotify or {}).get("artists", [])}
        ignore = set(ALWAYS_IGNORE)
        for section in CONFIG["sections"]:
            follow = tomllib.loads((ROOT / "sources" / f"{section}.toml").read_text()).get("follow", {})
            ignore |= {norm(x).lower() for x in follow.get("ignore", [])}
            for name in follow.get("artists", []):
                a = artists.setdefault(name, {"name": name, "score": 0.0})
                a["score"] += 5.0
                a["why"] = "on your list"
        self.phrases = []      # multi-word names: matched anywhere in the text
        self.words = {}        # one-word names: must be a whole billed act, see match()
        for a in artists.values():
            n = norm(a["name"]).lower()
            if len(n) < 2 or n in ignore:
                continue
            if " " in n:
                self.phrases.append((a, re.compile(rf"(?<!\w){re.escape(n)}(?!\w)")))
            elif a["score"] > self.words.get(n, {"score": -1})["score"]:
                self.words[n] = a

    # Where one act ends and the next begins in a billing like "Bonobo (DJ set) + Kokoroko with guests"
    SPLIT = re.compile(r"\s*(?:[:\-–—+,/|()\[\]•·!]|\band\b|\bwith\b|\bfeat\.?|\bft\.?|\bb2b\b|\bx\b|\bvs\.?"
                       r"|\bpresents?\b|\blive\b|\bdj set\b|\bplays\b|\bsupport\b|\bguests?\b)\s*", re.I)

    def match(self, texts: list[str]) -> dict | None:
        texts = [norm(t).lower() for t in texts if t]
        found = [a for a, pattern in self.phrases if any(pattern.search(t) for t in texts)]
        acts = {s.strip() for t in texts for s in self.SPLIT.split(t)}
        found += [self.words[s] for s in acts if s in self.words]
        if not found:
            return None
        a = max(found, key=lambda a: a["score"])              # strongest artist wins
        return {"name": a["name"], "why": a.get("why", ""), "tier": "top" if a["score"] >= 2.0 else "listen"}


# ---------------------------------------------------------------- data

def load(section: str, fans: Fans) -> dict:
    cfg = tomllib.loads((ROOT / "sources" / f"{section}.toml").read_text())
    data_file = ROOT / "data" / f"{section}.json"
    data = json.loads(data_file.read_text()) if data_file.exists() else {}
    scanned = data.get("sources", {})
    places = cfg.get("place", [])

    events: dict[tuple, dict] = {}
    statuses = []
    for place in places:
        place.setdefault("tags", [])
        place["count"] = 0
        urls = place.get("scan") or []
        for url in [urls] if isinstance(urls, str) else urls:
            src = scanned.get(url)
            if not src:
                statuses.append({"place": place["name"], "url": url, "status": "pending", "events": [], "message": ""})
                continue
            statuses.append(src)
            for ev in src.get("events", []):
                last = date.fromisoformat((ev.get("end") or ev["start"])[:10])
                if last < TODAY:
                    continue
                key = (slug(ev["title"]), ev["start"][:10])       # same gig listed twice -> once
                if key in events:
                    events[key]["tags"] = sorted(set(events[key]["tags"]) | set(place["tags"]))
                    continue
                place["count"] += 1
                seen = ev.get("first_seen")
                events[key] = {
                    **ev,
                    "place": place["name"],
                    "area": place.get("area", ""),
                    "listing": bool(place.get("listing")),
                    "tags": list(place["tags"]),
                    "fan": fans.match([ev["title"], *ev.get("performers", [])]),
                    "new": bool(seen) and datetime.fromisoformat(seen) >= NOW - timedelta(days=NEW_DAYS),
                }
    return {
        "slug": section,
        "title": cfg.get("section", {}).get("title", section.title()),
        "intro": cfg.get("section", {}).get("intro", ""),
        "places_first": cfg.get("section", {}).get("places_first", False),
        "places": places,
        "events": sorted(events.values(), key=lambda e: e["start"]),
        "statuses": statuses,
        "scanned_at": data.get("scanned_at", ""),
        "raw": data,
    }


# ---------------------------------------------------------------- pieces of HTML

def fmt_time(ev: dict) -> str:
    return "" if ev["all_day"] else ev["start"][11:16]


def badges(ev: dict) -> str:
    out = []
    if ev.get("fan"):
        fan = ev["fan"]
        out.append(f'<span class="badge fan {fan["tier"]}">♫ {esc(fan["name"])}</span>')
        if fan["why"]:
            out.append(f'<span class="why">{esc(fan["why"])}</span>')
    if ev.get("new"):
        out.append('<span class="badge new">New</span>')
    out += [f'<span class="tag">{esc(t)}</span>' for t in ev["tags"]]
    return "".join(out)


def event_item(ev: dict) -> str:
    d = date.fromisoformat(ev["start"][:10])
    if ev.get("listing") and ev.get("venue"):       # multi-venue page: name the actual venue
        meta = [fmt_time(ev), ev["venue"], f'via {ev["place"]}']
    else:
        meta = [fmt_time(ev), ev["place"], ev.get("area", "")]
    if ev.get("end") and ev["end"][:10] != ev["start"][:10]:
        meta.append("until " + date.fromisoformat(ev["end"][:10]).strftime("%-d %b"))
    title = esc(ev["title"])
    title = f'<a href="{esc(ev["url"])}" rel="noopener">{title}</a>' if ev.get("url") else title
    return f"""
      <li class="ev" data-tags="{' '.join(slug(t) for t in ev['tags'])}" data-fan="{ev['fan']['tier'] if ev.get('fan') else ''}" data-new="{int(ev.get('new', False))}">
        <time class="when" datetime="{esc(ev['start'])}"><span class="dow">{d:%a}</span><span class="day">{d.day}</span><span class="mon">{d:%b}</span></time>
        <div class="what">
          <h3>{title}</h3>
          <p class="meta">{esc(' · '.join(m for m in meta if m))}</p>
          <p class="labels">{badges(ev)}</p>
        </div>
      </li>"""


def events_block(sec: dict) -> str:
    if not sec["events"]:
        if any(p.get("scan") for p in sec["places"]):
            msg = "Nothing coming up found yet. The places below are checked every day."
        else:
            msg = f"No places to check yet. Add some to <code>sources/{sec['slug']}.toml</code>."
        return f'<section class="events"><h2>Coming up</h2><p class="empty">{msg}</p></section>'
    months: dict[str, list] = {}
    for ev in sec["events"]:
        months.setdefault(date.fromisoformat(ev["start"][:10]).strftime("%B %Y"), []).append(ev)
    groups = "".join(
        f'<div class="group"><h3 class="month">{m}</h3><ul class="evlist">{"".join(event_item(e) for e in evs)}</ul></div>'
        for m, evs in months.items())
    return f'<section class="events"><h2>Coming up</h2>{groups}<p class="empty filtered" hidden>Nothing matches this filter.</p></section>'


def place_item(p: dict) -> str:
    query = ", ".join(x for x in [p.get("address") or p["name"], p.get("area", ""), "London"] if x)
    name = esc(p["name"])
    name = f'<a href="{esc(p["link"])}" rel="noopener">{name}</a>' if p.get("link") else name
    bits = [f'<a href="https://www.google.com/maps/search/?api=1&amp;query={quote_plus(query)}" rel="noopener">Map</a>']
    if p.get("count"):
        bits.insert(0, f'{p["count"]} coming up')
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in p["tags"])
    notes = f'<p class="notes">{esc(p["notes"])}</p>' if p.get("notes") else ""
    area = f' <span class="area">{esc(p["area"])}</span>' if p.get("area") else ""
    return f"""
      <li class="place" data-tags="{' '.join(slug(t) for t in p['tags'])}">
        <h3>{name}{area}</h3>{notes}
        <p class="labels">{tags}<span class="links">{' · '.join(bits)}</span></p>
      </li>"""


def places_block(sec: dict) -> str:
    if not sec["places"]:
        return ""
    title = "Places" if sec["places_first"] else "Places checked"
    items = "".join(place_item(p) for p in sorted(sec["places"], key=lambda p: p["name"].lower()))
    return f'<section class="places"><h2>{title}</h2><div class="group"><ul class="placelist">{items}</ul></div></section>'


def filter_bar(sec: dict) -> str:
    counts = Counter(t for e in sec["events"] for t in e["tags"]) + Counter(t for p in sec["places"] for t in p["tags"])
    chips = ['<button class="chip" data-filter="all" aria-pressed="true">All</button>']
    if any(e["fan"] for e in sec["events"]):
        chips.append('<button class="chip" data-filter="fan" aria-pressed="false">♫ Artists you listen to</button>')
    if any(e["new"] for e in sec["events"]):
        chips.append('<button class="chip" data-filter="new" aria-pressed="false">New this week</button>')
    chips += [f'<button class="chip" data-filter="{slug(t)}" aria-pressed="false">{esc(t)}</button>'
              for t, _ in counts.most_common()]
    return f'<nav class="filters" aria-label="Filter">{"".join(chips)}</nav>' if len(chips) > 1 else ""


def status_block(sec: dict, fans: Fans) -> str:
    label = {"ok": "✓", "empty": "no events found", "error": "couldn't load, showing last results", "pending": "not checked yet"}
    rows = "".join(
        f'<tr class="st-{esc(s["status"])}"><td><a href="{esc(s["url"])}" rel="noopener">{esc(s["place"])}</a></td>'
        f'<td>{len(s.get("events", []))}</td><td>{esc(label.get(s["status"], s["status"]))}'
        f'{" <small>" + esc(s["message"]) + "</small>" if s.get("message") and s["status"] == "error" else ""}</td></tr>'
        for s in sec["statuses"])
    if sec["slug"] == "music":
        if fans.spotify:
            got = datetime.fromisoformat(fans.spotify["fetched_at"])
            rows += (f'<tr class="st-ok"><td>Spotify</td><td></td><td>✓ {len(fans.spotify["artists"])} artists, '
                     f'updated {got:%-d %b}</td></tr>')
        else:
            rows += '<tr class="st-empty"><td>Spotify</td><td></td><td>not connected</td></tr>'
    if not rows:
        return ""
    problems = sum(s["status"] != "ok" for s in sec["statuses"])
    summary = f'{len(sec["statuses"])} pages checked' + (f', {problems} need a look' if problems else "")
    when = f' · last check {datetime.fromisoformat(sec["scanned_at"]):%-d %b, %H:%M}' if sec["scanned_at"] else ""
    return (f'<details class="status"><summary>{summary}{when}</summary>'
            f'<table><thead><tr><th>Page</th><th>Events</th><th>Status</th></tr></thead><tbody>{rows}</tbody></table></details>')


def page(title: str, body: str, current: str, sections: list[dict]) -> str:
    nav = "".join(
        f'<a href="{s["slug"]}.html"{" aria-current=page" if s["slug"] == current else ""}>{esc(s["title"])}</a>'
        for s in sections)
    site_title = esc(CONFIG.get("title", "Hobbies"))
    full_title = site_title if current == "home" else f"{esc(title)} · {site_title}"
    return f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{full_title}</title>
<link rel="stylesheet" href="style.css">
</head>
<body data-section="{current}">
<header class="top"><div class="wrap">
  <a class="brand" href="index.html"{" aria-current=page" if current == "home" else ""}>{site_title}</a>
  <nav class="menu">{nav}</nav>
</div></header>
<main class="wrap">
{body}
</main>
<script src="filter.js"></script>
</body>
</html>
"""


def foryou_block(events: list[dict], limit: int | None = None) -> str:
    """Events by artists you listen to: the strongest matches first, then by date."""
    picks = sorted((e for e in events if e.get("fan")),
                   key=lambda e: (e["fan"]["tier"] != "top", e["start"]))[:limit]
    if not picks:
        return ""
    return (f'<section class="foryou"><h2>For you</h2>'
            f'<p class="sub">By artists you listen to: your most-played first, then by date.</p>'
            f'<div class="group"><ul class="evlist">{"".join(event_item(e) for e in picks)}</ul></div></section>')


def section_page(sec: dict, sections: list[dict], fans: Fans) -> str:
    blocks = [events_block(sec), places_block(sec)]
    if sec["places_first"]:
        blocks.reverse()
        if not sec["events"]:
            blocks = [blocks[0]] if sec["places"] else blocks
    body = f"""
<div class="intro"><h1>{esc(sec['title'])}</h1><p>{esc(sec['intro'])}</p></div>
{filter_bar(sec)}
{foryou_block(sec['events'])}
{''.join(blocks)}
{status_block(sec, fans)}"""
    return page(sec["title"], body, sec["slug"], sections)


def home_page(sections: list[dict]) -> str:
    cards = []
    for s in sections:
        n_ev, n_new = len(s["events"]), sum(e["new"] for e in s["events"])
        stats = [f"{n_ev} coming up" if n_ev else "", f"{n_new} new" if n_new else "",
                 (f'{len(s["places"])} place' + ("s" if len(s["places"]) != 1 else "")) if s["places"] else "no places yet"]
        cards.append(f"""
  <a class="card" href="{s['slug']}.html" data-section="{s['slug']}">
    <h2>{esc(s['title'])}</h2><p>{esc(s['intro'])}</p>
    <p class="stats">{esc(' · '.join(x for x in stats if x))}</p>
  </a>""")
    soon = sorted((e for s in sections for e in s["events"]
                   if date.fromisoformat(e["start"][:10]) <= TODAY + timedelta(days=7)), key=lambda e: e["start"])
    week = (f'<section class="events"><h2>This week</h2><div class="group"><ul class="evlist">'
            f'{"".join(event_item(e) for e in soon[:15])}</ul></div></section>') if soon else ""
    body = f"""
<div class="intro"><h1>{esc(CONFIG.get('title', 'Hobbies'))}</h1><p>{esc(CONFIG.get('tagline', ''))}</p></div>
<div class="cards">{''.join(cards)}</div>
{foryou_block([e for s in sections for e in s["events"]], limit=12)}
{week}"""
    return page("Home", body, "home", sections)


def main() -> None:
    fans = Fans()
    sections = [load(s, fans) for s in CONFIG["sections"]]
    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "data").mkdir(parents=True)
    for f in (ROOT / "static").iterdir():
        shutil.copy(f, SITE / f.name)
    (SITE / "index.html").write_text(home_page(sections))
    for sec in sections:
        (SITE / f"{sec['slug']}.html").write_text(section_page(sec, sections, fans))
        # published so tomorrow's scan (on GitHub) knows what was already seen
        (SITE / "data" / f"{sec['slug']}.json").write_text(json.dumps(sec["raw"], ensure_ascii=False))
    (SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    total = sum(len(s["events"]) for s in sections)
    print(f"Built {len(sections) + 1} pages, {total} upcoming events -> {SITE / 'index.html'}")


if __name__ == "__main__":
    main()
