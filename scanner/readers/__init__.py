"""Custom readers for sites the generic scanner can't read.

A reader is a file here, e.g. readers/cafeoto.py, used by adding
`reader = "cafeoto"` to that place in sources/*.toml. It defines:

    def read(url, fetch):
        text, content_type = fetch(url)
        ...
        return [{"title": ..., "start": "2026-12-20T19:30", "url": ..., "venue": ...}, ...]

Each dict may also carry "end", "performers" (list of names) and "image".
"""
