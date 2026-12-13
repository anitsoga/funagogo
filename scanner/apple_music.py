#!/usr/bin/env python3
"""Optional: add the artists in the Music app's library (Apple Music / iTunes) to your taste.

Run locally on a Mac, from the repository folder (macOS asks once to let the Terminal or
editor control Music):

    python3 scanner/apple_music.py

It reads every song's artist, play count and "favourite" mark, keeps the artists you have
played or collected, checks each name against Deezer (to drop album names and typos), and
writes data/apple_music.json. Composers are left out: those belong in sources/taste.toml.

The daily job on GitHub can't see your Mac, so the same list goes into a repository secret
named APPLE_MUSIC (the script copies it to the clipboard). Run it again whenever your
library changes a lot.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from taste import composer_key, deezer_artist, norm  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "apple_music.json"
CACHE = ROOT / "data" / "apple_music_deezer.json"   # name -> Deezer artist, so reruns are quick
MIN_SCORE = 0.8           # about one album, or a few plays
MAX_SCORE = 3.0           # Spotify's current favourites still come first
ONE_WORD_MIN_FANS = 1000  # a one-word name must be a known act on Deezer ("Bonobo", not "bolivian")

JXA = """
const t = Application("Music").libraryPlaylists[0].tracks;
let fav; try { fav = t.favorited(); } catch (e) { try { fav = t.loved(); } catch (e2) { fav = []; } }
JSON.stringify({artist: t.artist(), albumArtist: t.albumArtist(), genre: t.genre(),
                plays: t.playedCount(), fav: fav});
"""
NOT_ARTISTS = re.compile(r"(?i)^(various( artists)?|vrious artists|va|aavv|unknown( artist)?|soundtrack|"
                         r"original (motion picture )?soundtrack|anonymous|traditional|n/?a)$|soundtrack|\bost\b")
ROLE = re.compile(r"(?i),?\s*\b(piano|violin|viola|cello|conductor|soprano|mezzo-soprano|tenor|baritone|"
                  r"bass|guitar|harpsichord|organ|clarinet|flute|oboe|horn|trumpet)\b\.?$")
GENRE_WORDS = {"tango", "jazz", "blues", "rock", "folk", "folklore", "classical", "soul", "funk", "reggae",
               "samba", "opera", "pop", "rap", "latin", "world", "electronic", "ambient", "soundtrack"}
SPLIT = re.compile(r"\s*(?:;|/|\s-\s|,|&|\band\b|\bwith\b|\by\b|\bfeat\.?|\bft\.?|\bfeaturing\b)\s*", re.I)


def read_library() -> dict:
    run = subprocess.run(["osascript", "-l", "JavaScript", "-e", JXA], capture_output=True, text=True)
    if run.returncode:
        sys.exit("Couldn't read the Music app. If macOS refused, allow it in System Settings > "
                 "Privacy & Security > Automation, then run this again.\n" + run.stderr.strip())
    return json.loads(run.stdout)


def clean(name: str) -> str:
    name = ROLE.sub("", re.sub(r"\s+", " ", name or "").strip(" ,;"))
    m = re.fullmatch(r"([^,]+),\s*([^,]+)", name)            # "Ainsley, John Mark"
    if m and len(m.group(2).split()) <= 2 and not re.search(r"(?i)\b(the|and|quartet|trio|orchestra)\b", name):
        name = f"{m.group(2)} {m.group(1)}"
    return name


def score(plays: int, songs: int, favs: int) -> float:
    return min(MAX_SCORE, 0.4 * math.log1p(plays) + 0.3 * math.log1p(songs) + 0.5 * min(favs, 2))


def main() -> None:
    lib = read_library()
    n = len(lib["artist"])
    credits: dict[str, dict] = defaultdict(lambda: {"songs": 0, "plays": 0, "favs": 0, "genres": Counter()})
    for i in range(n):
        name = lib["artist"][i] if not NOT_ARTISTS.search(lib["artist"][i] or "x") else lib["albumArtist"][i]
        name = clean(name)
        if not name or NOT_ARTISTS.search(name):
            continue
        c = credits[name]
        c["songs"] += 1
        c["plays"] += lib["plays"][i] or 0
        c["favs"] += bool(lib["fav"][i]) if lib["fav"] else 0
        if lib["genre"][i]:
            c["genres"][lib["genre"][i]] += 1
    print(f"Music library: {n} songs, {len(credits)} artist credits.")

    found: dict[int, dict] = {}                     # Deezer id -> merged entry
    lookups: dict[str, dict | None] = json.loads(CACHE.read_text()) if CACHE.exists() else {}

    def lookup(name: str) -> dict | None:
        key = norm(name).lower()
        if key not in lookups:
            try:
                hit = deezer_artist(name)
            except Exception:                        # offline or rate-limited: skip this one
                hit = None
            if hit and " " not in key and (hit.get("nb_fan", 0) < ONE_WORD_MIN_FANS or key in GENRE_WORDS):
                hit = None
            lookups[key] = hit
        return lookups[key]

    ranked = sorted(credits.items(), key=lambda kv: -score(kv[1]["plays"], kv[1]["songs"], kv[1]["favs"]))
    for name, c in ranked:
        if score(c["plays"], c["songs"], c["favs"]) < MIN_SCORE / 2:
            break
        hit = None if re.search(r"[;/]", name) else lookup(name)   # "A;B" credits: always split
        parts = [hit] if hit else [lookup(p) for p in SPLIT.split(name) if len(p) > 1 and p != name]
        for h in filter(None, parts):
            if composer_key(h["name"]) or re.search(r"[;/]", h["name"]) or norm(h["name"]).lower() in GENRE_WORDS:
                continue                             # composers are matched in programmes, not here
            e = found.setdefault(h["id"], {"name": h["name"], "songs": 0, "plays": 0, "favs": 0})
            e["songs"] += c["songs"]
            e["plays"] += c["plays"]
            e["favs"] += c["favs"]

    OUT.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(lookups, ensure_ascii=False))
    artists = []
    for e in found.values():
        s = score(e["plays"], e["songs"], e["favs"])
        if s < MIN_SCORE:
            continue
        why = (f"{e['plays']} play{'s' * (e['plays'] > 1)} in your Apple Music" if e["plays"]
               else f"{e['songs']} song{'s' * (e['songs'] > 1)} in your Apple Music")
        artists.append({"name": e["name"], "score": round(s, 2), "why": why})
    artists.sort(key=lambda a: -a["score"])

    data = {"built_at": datetime.now().astimezone().isoformat(timespec="minutes"), "artists": artists}
    OUT.parent.mkdir(exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(text)
    print(f"Kept {len(artists)} artists (written to {OUT.relative_to(ROOT)}, {len(text) // 1024} KB).")
    print("Top:", ", ".join(a["name"] for a in artists[:12]))

    copied = subprocess.run(["pbcopy"], input=text, text=True).returncode == 0
    print(f"""
Last step: give the list to GitHub so the daily update uses it. In the repository's
Settings > Secrets and variables > Actions, add (or update) a repository secret:

  Name:  APPLE_MUSIC
  Value: {"already on your clipboard: just paste" if copied else "the contents of data/apple_music.json"}
""")


if __name__ == "__main__":
    main()
