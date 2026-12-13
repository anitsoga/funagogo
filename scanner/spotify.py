#!/usr/bin/env python3
"""Fetch the artists you listen to on Spotify -> data/spotify.json.

That file is used to rank events (artists you play most come first) and is never
published: only the artists that match an actual event appear on the site.
Artist names are never printed either, because GitHub Actions logs are public.

Login comes from environment variables (on GitHub, repository secrets)
SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REFRESH_TOKEN,
or from .spotify.json, written by scanner/spotify_login.py on your Mac.

Usage:  python3 scanner/spotify.py
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_CREDS = ROOT / ".spotify.json"
OUT = ROOT / "data" / "spotify.json"
API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SAVED_TRACKS_MAX = 2000          # how far back into "Liked Songs" to look

# (time_range, how it reads on the site, weight). Spotify: short_term ~ 4 weeks,
# medium_term ~ 6 months, long_term ~ 1 year.
TOP_RANGES = [("short_term", "last 4 weeks", 3.0),
              ("medium_term", "last 6 months", 2.0),
              ("long_term", "last year", 1.5)]


class SpotifyLoginError(Exception):
    pass


def write_local(creds: dict) -> None:
    LOCAL_CREDS.write_text(json.dumps(creds, indent=1))
    LOCAL_CREDS.chmod(0o600)


def credentials() -> tuple[dict | None, str]:
    keys = ("client_id", "client_secret", "refresh_token")
    env = {k: os.environ.get(f"SPOTIFY_{k.upper()}", "").strip() for k in keys}
    if all(env.values()):
        return env, "env"
    if LOCAL_CREDS.exists():
        creds = json.loads(LOCAL_CREDS.read_text())
        if all(creds.get(k) for k in keys):
            return creds, "file"
    return None, ""


def token_request(creds: dict, fields: dict) -> dict:
    basic = base64.b64encode(f"{creds['client_id']}:{creds['client_secret']}".encode()).decode()
    req = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(fields).encode(), headers={
        "Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (400, 401):
            detail = e.read().decode(errors="replace")[:200]
            raise SpotifyLoginError(f"Spotify refused the login ({detail}). "
                                    "Run python3 scanner/spotify_login.py on your Mac.") from None
        raise


def access_token(creds: dict, source: str) -> str:
    tok = token_request(creds, {"grant_type": "refresh_token", "refresh_token": creds["refresh_token"]})
    new = tok.get("refresh_token")
    if new and new != creds["refresh_token"]:          # Spotify sometimes replaces it
        if source == "file":
            creds["refresh_token"] = new
            write_local(creds)
        else:
            print("::warning::Spotify issued a new login token, which GitHub can't save. If a later run "
                  "says Spotify needs reconnecting, run scanner/spotify_login.py and update the secret.")
    return tok["access_token"]


def get(token: str, path: str, **params) -> dict:
    url = path if path.startswith("http") else f"{API}{path}"
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:               # rate limited: wait as told
                time.sleep(min(int(e.headers.get("Retry-After", "5")), 60))
                continue
            raise
    return {}


def collect(token: str) -> list[dict]:
    artists: dict[str, dict] = {}

    def add(a: dict, points: float, priority: int, why: str) -> None:
        name = (a or {}).get("name")
        if not name:
            return
        e = artists.setdefault(name, {"name": name, "id": a.get("id", ""), "score": 0.0, "reasons": []})
        e["score"] += points
        e["reasons"].append((priority, why))

    for priority, (rng, label, weight) in enumerate(TOP_RANGES):
        items = get(token, "/me/top/artists", time_range=rng, limit=50).get("items", [])
        try:                                                   # Spotify serves up to ~100
            items += get(token, "/me/top/artists", time_range=rng, limit=50, offset=49).get("items", [])
        except urllib.error.HTTPError:
            pass
        seen: set[str] = set()
        for a in items:
            if a.get("id") in seen:
                continue
            seen.add(a.get("id"))
            rank = len(seen)
            add(a, weight * (1 - (rank - 1) / 100), priority, f"your #{rank}, {label}")

    after = None
    while True:                                                # artists you follow
        params = {"type": "artist", "limit": 50, **({"after": after} if after else {})}
        page = get(token, "/me/following", **params).get("artists", {})
        for a in page.get("items", []):
            add(a, 1.0, 3, "you follow them")
        after = (page.get("cursors") or {}).get("after")
        if not page.get("next") or not after:
            break

    saved: Counter = Counter()                                 # Liked Songs
    url, fetched = f"{API}/me/tracks?limit=50", 0
    while url and fetched < SAVED_TRACKS_MAX:
        page = get(token, url)
        for item in page.get("items", []):
            for a in ((item or {}).get("track") or {}).get("artists", []):
                saved[(a.get("name"), a.get("id"))] += 1
        fetched += len(page.get("items", []))
        url = page.get("next")
    for (name, aid), n in saved.items():
        add({"name": name, "id": aid}, min(0.25 * n, 2.0), 4, f"{n} liked song{'s' if n > 1 else ''}")

    recent: Counter = Counter()                                # last 50 plays
    for item in get(token, "/me/player/recently-played", limit=50).get("items", []):
        for a in ((item or {}).get("track") or {}).get("artists", []):
            recent[(a.get("name"), a.get("id"))] += 1
    for (name, aid), n in recent.items():
        add({"name": name, "id": aid}, min(0.5 * n, 2.0), 5, "played recently")

    out = []
    for e in artists.values():
        out.append({"name": e["name"], "id": e["id"], "score": round(e["score"], 3),
                    "why": min(e["reasons"])[1]})
    return sorted(out, key=lambda e: -e["score"])


def report(value: str) -> None:
    """Tell the GitHub workflow how it went (ok / failed / error / skipped)."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"spotify={value}\n")


def main() -> list[dict]:
    creds, source = credentials()
    if not creds:
        print("Spotify: not connected, skipping.")
        report("skipped")
        return []
    try:
        artists = collect(access_token(creds, source))
    except SpotifyLoginError as e:
        print(f"::error::{e}")
        report("failed")
        return []
    except Exception as e:                                     # network trouble etc.: try again tomorrow
        print(f"::warning::Spotify fetch failed: {type(e).__name__}: {e}")
        report("error")
        return []
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"fetched_at": datetime.now().astimezone().isoformat(timespec="minutes"),
                               "artists": artists}, indent=1, ensure_ascii=False))
    print(f"Spotify: {len(artists)} artists.")
    report("ok")
    return artists


if __name__ == "__main__":
    main()
