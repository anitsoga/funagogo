#!/usr/bin/env python3
"""Look-ups that need the internet, run after scanning -> data/enrich.json:

  fans   Deezer fan counts for jazz acts you don't already listen to, so very big names
         ("everyone likes them") can be shown too (threshold: big_name_fans in taste.toml)
  (film review scores are added by the cinema readers themselves, see readers/film_ratings.py)

Usage:  python3 scanner/enrich.py
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
import taste  # noqa: E402
from scan import fetch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "enrich.json"
MAX_ACTS = 400


def jazz_fans(fans: build.Fans) -> dict[str, int]:
    data_file = ROOT / "data" / "jazz.json"
    if not data_file.exists():
        return {}
    acts: list[str] = []
    for src in json.loads(data_file.read_text()).get("sources", {}).values():
        for ev in src.get("events", []):
            if fans.match([ev["title"], *ev.get("performers", [])]):
                continue                                   # already picked as one of yours
            acts += [a for a in build.acts_of(ev) if 2 < len(a) < 60]
    out: dict[str, int] = {}
    for name in list(dict.fromkeys(acts))[:MAX_ACTS]:
        try:
            hit = taste.deezer_artist(name)
        except Exception:
            continue
        if hit:
            out[taste.norm(name).lower()] = hit.get("nb_fan", 0)
    return out


def film_scores() -> dict[str, list]:
    data_file = ROOT / "data" / "movies.json"
    if not data_file.exists() or not (ROOT / "scanner" / "readers" / "film_ratings.py").exists():
        return {}
    ratings = importlib.import_module("readers.film_ratings")
    titles = {build.slug(ev["title"]): ev["title"]
              for src in json.loads(data_file.read_text()).get("sources", {}).values()
              for ev in src.get("events", [])}
    out = {}
    for key, title in titles.items():
        try:
            r = ratings.rating(title, fetch=fetch)
        except Exception:
            continue
        if r:
            out[key] = list(r)
    return out


def main() -> None:
    fans = build.Fans(taste.load().get("artists", []))
    result = {"fans": jazz_fans(fans), "films": {}}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"Enrich: {len(result['fans'])} jazz acts looked up, {len(result['films'])} films rated.")


if __name__ == "__main__":
    main()
