"""Custom readers for sites the generic scanner can't read.

A reader is a file here, e.g. readers/wigmore.py, used by adding
`reader = "wigmore"` to that place in sources/*.toml. It defines:

    def read(url, fetch):
        text, content_type = fetch(url)       # raises urllib.error.HTTPError on 4xx/5xx
        ...
        return [{"title": ..., "start": "2026-12-20T19:30", "url": ..., "venue": ...}, ...]

Required per event: "title", "start" (ISO "2026-12-20T19:30", or "2026-12-20" for all-day).
Optional: "end", "url", "venue", "image",
          "performers" (list of names: acts, soloists, DJs),
          "details"    (programme / description text; composers are matched here),
          "cast"       (list of famous names, theatre/film),
          "rating"     (review score out of 5) + "rating_source" (e.g. "Guardian"),
          "tags"       (list, e.g. ["musical"]).

Test one:  python3 scanner/scan.py --try URL --reader NAME
Standard library only. Be polite: fetch at most ~150 pages per run and pause briefly
(time.sleep(0.3)) between detail pages.
"""
