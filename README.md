# Hobbies website

A small personal site with three pages: **Music**, **Hobbies** and **Nice spots**.
Every morning GitHub checks the places listed for each page, picks up upcoming events,
and republishes the site.

## What lives where

| File | What it is |
|---|---|
| `sources/music.toml` | Venues/listings for gigs, plus the **artists you follow** (their gigs get a ★) |
| `sources/hobbies.toml` | Places for classes, workshops, activities |
| `sources/spots.toml` | Nice spots (shown as a list of places with map links) |
| `site.toml` | Site title, tagline, menu order, your domain |
| `scanner/scan.py` | Visits each `scan` page and saves the events it finds to `data/` |
| `scanner/build.py` | Turns the lists + scan results into the web pages in `site/` |
| `scanner/readers/` | Custom readers for sites the general scanner can't read |
| `static/` | Stylesheet and the filter-button script |
| `.github/workflows/publish.yml` | The daily job on GitHub: scan → build → publish |

`data/` and `site/` are generated and not stored in git.

## Adding a place

Copy a `[[place]]` block in the right `sources/*.toml` file and fill it in. Give it a
`scan` URL if it has a page listing upcoming events. Push, and the site rebuilds in a
couple of minutes.

## How events are found

The scanner reads the event data many venue and ticketing sites embed for Google
(schema.org JSON-LD), and calendar feeds (`.ics`). Sites without either show up as
"no events found" in the **pages checked** box at the bottom of each page; those need
a small custom reader in `scanner/readers/` (see the note in `readers/__init__.py`).

Try a page before adding it:

    python3 scanner/scan.py --try https://venue.com/whats-on

If a page fails to load one day, its last results are kept.

**New** badges mark events first seen in the last 7 days (`new_days` in `site.toml`).
When a place is first added, what's already listed sets the baseline and isn't marked New.

## Preview on this Mac

    python3 scanner/scan.py     # optional: fetch fresh events
    python3 scanner/build.py
    open site/index.html

Needs only Python 3.11+ (no packages).

## Publishing (one-time setup)

1. Buy the domain; put it in `site.toml` as `domain = "example.com"`.
2. GitHub repo **Settings → Pages**: Source = **GitHub Actions**; Custom domain = your domain;
   tick **Enforce HTTPS** once it is offered.
3. At the domain registrar, add DNS records pointing at GitHub Pages
   (A records `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   for the bare domain, and a CNAME `www → anitsoga.github.io`).
4. Recommended: verify the domain under GitHub **Settings → Pages** (account level) so no
   one else's repo can use it.

The custom domain matters: without it, GitHub would publish this repo under the lab
site's domain (palmigianolab.com/hobbies), because the lab site owns the account's default domain.

## Things to know

- The pages carry `noindex` and `robots.txt` blocks search engines, but the site is public
  to anyone with the link, and so is the repo.
- GitHub pauses scheduled jobs in a public repo after **60 days with no commits**; it emails
  a warning first. Any commit (or the "Run workflow" button) restarts it.
- To rerun without a commit: GitHub → Actions → **Scan and publish** → Run workflow.
