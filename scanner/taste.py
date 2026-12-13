#!/usr/bin/env python3
"""Everything the site knows about your taste -> data/artists.json (never published).

Combines:
  - Spotify (data/spotify.json, from spotify.py): who you play, follow and like
  - optionally, the Music app's library (data/apple_music.json, from apple_music.py)
  - your own lists (sources/taste.toml)
  - artists similar to your top ones, from Deezer's free related-artists data
Composers are kept apart from artists: they're matched in concert programmes.

Usage:  python3 scanner/taste.py            (online: includes similar artists)
        python3 scanner/taste.py --offline  (no internet)
"""
from __future__ import annotations

import json
import re
import sys
import time
import tomllib
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "artists.json"
SIMILAR_FROM = 40          # look up similar artists for your top N
SIMILAR_EACH = 15          # ...taking this many for each
COMPOSER_MIN = 1.0         # Spotify composers need at least this score to count

# Composer surname -> spellings found in programmes. Used to (a) recognise composers among
# your Spotify artists and (b) find them in concert programmes.
COMPOSERS = {
    "Albéniz": ["albeniz"], "Arensky": ["arensky", "arenski"], "Bach": ["bach"],
    "Barber": ["samuel barber"], "Bartók": ["bartok"], "Beethoven": ["beethoven"], "Berg": ["alban berg"],
    "Berlioz": ["berlioz"], "Bizet": ["bizet"], "Borodin": ["borodin"], "Brahms": ["brahms"],
    "Britten": ["britten"], "Bruch": ["bruch"], "Bruckner": ["bruckner"], "Busoni": ["busoni"],
    "Byrd": ["byrd"], "Chausson": ["chausson"], "Chopin": ["chopin"], "Copland": ["copland"],
    "Debussy": ["debussy"], "Delius": ["delius"], "Dohnányi": ["dohnanyi"], "Dowland": ["dowland"],
    "Dvořák": ["dvorak"], "Elgar": ["elgar"], "Enescu": ["enescu", "enesco"], "Falla": ["de falla"],
    "Fauré": ["faure"], "Field": ["john field"], "Franck": ["cesar franck"], "Gershwin": ["gershwin"],
    "Glass": ["philip glass"], "Glazunov": ["glazunov"], "Glinka": ["glinka"], "Górecki": ["gorecki"],
    "Granados": ["granados"], "Grieg": ["grieg"], "Handel": ["handel"], "Haydn": ["haydn"],
    "Hindemith": ["hindemith"], "Holst": ["holst"], "Janáček": ["janacek"], "Kodály": ["kodaly"],
    "Korngold": ["korngold"], "Ligeti": ["ligeti"], "Liszt": ["liszt"], "Mahler": ["mahler"],
    "Martinů": ["martinu"], "Medtner": ["medtner"], "Mendelssohn": ["mendelssohn"],
    "Messiaen": ["messiaen"], "Monteverdi": ["monteverdi"], "Mozart": ["mozart"],
    "Mussorgsky": ["mussorgsky", "musorgsky", "moussorgsky"], "Nielsen": ["carl nielsen"],
    "Pärt": ["arvo part"], "Poulenc": ["poulenc"], "Prokofiev": ["prokofiev", "prokofieff"],
    "Puccini": ["puccini"], "Purcell": ["purcell"], "Rachmaninoff": ["rachmaninoff", "rachmaninov"],
    "Ravel": ["ravel"], "Reich": ["steve reich"], "Rimsky-Korsakov": ["rimsky-korsakov", "rimsky korsakov"],
    "Saint-Saëns": ["saint-saens"], "Satie": ["satie"], "Scarlatti": ["scarlatti"],
    "Schnittke": ["schnittke"], "Schoenberg": ["schoenberg", "schonberg"], "Schubert": ["schubert"],
    "Schumann": ["schumann"], "Scriabin": ["scriabin", "skryabin"], "Shostakovich": ["shostakovich"],
    "Sibelius": ["sibelius"], "Smetana": ["smetana"], "Strauss": ["strauss"], "Stravinsky": ["stravinsky"],
    "Suk": ["josef suk"], "Szymanowski": ["szymanowski"], "Taneyev": ["taneyev"],
    "Tchaikovsky": ["tchaikovsky", "tchaikovski", "chaikovsky", "tschaikowsky", "tchaikowsky"],
    "Telemann": ["telemann"], "Vaughan Williams": ["vaughan williams"], "Verdi": ["verdi"],
    "Vivaldi": ["vivaldi"], "Wagner": ["wagner"], "Weinberg": ["weinberg"], "Wieniawski": ["wieniawski"],
}


def norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.replace("&", " and ").replace("’", "'")).strip()


def composer_key(name: str) -> str | None:
    """'Johannes Brahms' -> 'Brahms'; None if not a known composer."""
    n = norm(name).lower()
    for key, spellings in COMPOSERS.items():
        if any(re.search(rf"(?<!\w){re.escape(sp)}$", n) for sp in spellings + [norm(key).lower()]):
            # surname must end the name ("Johannes Brahms"), not just appear in it
            if " " in spellings[0] and spellings[0] not in n:
                continue
            return key
    return None


def deezer(path: str, **params) -> dict:
    url = f"https://api.deezer.com{path}?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "funagogo-site/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    time.sleep(0.15)                                       # Deezer allows ~50 requests / 5 s
    return data


def deezer_artist(name: str) -> dict | None:
    """The Deezer artist with exactly this name (the most-followed one), or None."""
    hits = deezer("/search/artist", q=name, limit=10).get("data", [])
    exact = [h for h in hits if norm(h.get("name", "")).lower() == norm(name).lower()]
    return max(exact, key=lambda h: h.get("nb_fan", 0)) if exact else None


def collect(online: bool = True) -> dict:
    cfg = tomllib.loads((ROOT / "sources" / "taste.toml").read_text())
    spotify_file = ROOT / "data" / "spotify.json"
    spotify = json.loads(spotify_file.read_text()) if spotify_file.exists() else {}
    ignore = {norm(x).lower() for x in cfg.get("ignore", {}).get("artists", [])}
    artists: dict[str, dict] = {}
    composers: dict[str, dict] = {}

    def add_artist(name, score, why, source):
        if not name or norm(name).lower() in ignore:
            return
        cur = artists.get(name)
        if cur is None or score > cur["score"]:
            artists[name] = {"name": name, "score": round(score, 3), "why": why, "source": source}

    def add_composer(key, score, why):
        cur = composers.get(key)
        if cur is None or score > cur["score"]:
            composers[key] = {"name": key, "score": round(score, 3), "why": why,
                              "spellings": COMPOSERS.get(key, [norm(key).lower()])}

    for a in spotify.get("artists", []):
        # composers appear on Spotify under full names ("Johannes Brahms"); a one-word act like
        # "berlioz" is a producer, not Hector Berlioz
        key = composer_key(a["name"]) if " " in a["name"].strip() else None
        if key:
            if a["score"] >= COMPOSER_MIN:        # only composers you really play
                add_composer(key, a["score"], a.get("why", ""))
        else:
            add_artist(a["name"], a["score"], a.get("why", ""), "spotify")

    apple_file = ROOT / "data" / "apple_music.json"           # optional, from apple_music.py
    for a in (json.loads(apple_file.read_text()) if apple_file.exists() else {}).get("artists", []):
        if not composer_key(a["name"]):
            add_artist(a["name"], a["score"], a.get("why", ""), "apple")

    for name in cfg.get("classical", {}).get("composers", []):
        key = composer_key(name) or name
        add_composer(key, 2.0, "")
    for section in ("classical", "jazz", "nightout"):
        block = cfg.get(section, {})
        for name in block.get("performers", []) + block.get("artists", []):
            add_artist(name, 2.5, "", "taste")

    # similar artists come from what you play now (Spotify and your lists), not the old library
    similar_from = sorted((a for a in artists.values() if a["source"] != "apple"),
                          key=lambda a: -a["score"])[:SIMILAR_FROM]
    pinned = cfg.get("deezer_ids", {})
    looked_up = 0
    if online:
        for parent in similar_from:
            try:
                found = ({"id": pinned[parent["name"]]} if parent["name"] in pinned
                         else deezer_artist(parent["name"]))
                if not found:
                    continue
                related = deezer(f"/artist/{found['id']}/related", limit=SIMILAR_EACH).get("data", [])
            except Exception as e:                                       # keep going without
                print(f"  similar artists: skipped one ({type(e).__name__})")
                continue
            looked_up += 1
            for i, r in enumerate(related):
                score = 0.35 * min(parent["score"], 3.0) * (1 - i / (SIMILAR_EACH + 5))
                if r.get("name") not in artists or artists[r["name"]]["source"] == "similar":
                    add_artist(r.get("name"), score, f"similar to {parent['name']}", "similar")

    result = {
        "built_at": datetime.now().astimezone().isoformat(timespec="minutes"),
        "artists": sorted(artists.values(), key=lambda a: -a["score"]),
        "composers": sorted(composers.values(), key=lambda c: -c["score"]),
    }
    counts = Counter_by_source(result["artists"])
    print(f"Taste: {len(result['composers'])} composers, {len(result['artists'])} artists "
          f"({counts}); similar looked up for {looked_up}.")
    return result


def Counter_by_source(artists: list[dict]) -> str:
    out: dict[str, int] = {}
    for a in artists:
        out[a["source"]] = out.get(a["source"], 0) + 1
    return ", ".join(f"{n} {k}" for k, n in sorted(out.items()))


def load() -> dict:
    """What build.py uses: the saved file, or an offline version if there isn't one."""
    if OUT.exists():
        return json.loads(OUT.read_text())
    return collect(online=False)


def main(argv: list[str]) -> None:
    result = collect(online="--offline" not in argv)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
