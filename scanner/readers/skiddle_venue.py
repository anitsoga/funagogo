"""A venue's page on Skiddle (skiddle.com/whats-on/London/<Venue>/), with line-ups.

The page carries schema.org JSON-LD (the venue, its upcoming events and their performers).
Skiddle sometimes answers automated visits with a browser check (AWS WAF) instead of the
page; that counts as a failed visit, so the last results are kept rather than emptied.

    [[place]]
    name   = "XOYO"
    scan   = "https://www.skiddle.com/whats-on/London/XOYO/"
    reader = "skiddle_venue"
"""
from __future__ import annotations

import json
import re


def _nodes(page: str) -> list[dict]:
    out = []
    for block in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if str(node.get("@type", "")).endswith("Event"):
                    out.append(node)
                stack += [v for v in node.values() if isinstance(v, (dict, list))]
            elif isinstance(node, list):
                stack += node
    return out


def read(url, fetch):
    page, _ = fetch(url)
    if "awsWafCookieDomainList" in page or "application/ld+json" not in page:
        raise RuntimeError("Skiddle showed a browser check instead of the page (bot protection)")
    events = []
    for n in _nodes(page):
        loc = n.get("location") if isinstance(n.get("location"), dict) else {}
        image = n.get("image")
        events.append({
            "title": str(n.get("name") or "").strip(),
            "start": str(n.get("startDate") or ""),
            "end": str(n.get("endDate") or ""),
            "url": str(n.get("url") or ""),
            "venue": str(loc.get("name") or ""),
            "performers": [p.get("name") for p in n.get("performer") or []
                           if isinstance(p, dict) and p.get("name")],
            "image": image[0] if isinstance(image, list) and image else image if isinstance(image, str) else "",
        })
    return [e for e in events if e["title"] and e["start"]]
