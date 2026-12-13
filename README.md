# funagogo.com

A small personal site with three pages: **Music**, **Hobbies** and **Nice spots**.
Every morning GitHub checks the places listed for each page, picks up upcoming events,
ranks them against the artists you listen to on Spotify, and republishes the site.

Repo: https://github.com/anitsoga/funagogo · Live: https://funagogo.com

## What lives where

| File | What it is |
|---|---|
| `sources/music.toml` | Venues/listings for gigs, plus extra artists to treat as favourites |
| `sources/hobbies.toml` | Places for classes, workshops, activities |
| `sources/spots.toml` | Nice spots (shown as a list of places with map links) |
| `site.toml` | Site title, tagline, menu order, domain |
| `scanner/scan.py` | Visits each `scan` page and saves the events it finds to `data/` |
| `scanner/spotify.py` | Fetches the artists you listen to → `data/spotify.json` (never published) |
| `scanner/spotify_login.py` | One-time Spotify login, run on your Mac (again every ~6 months) |
| `scanner/build.py` | Turns the lists + scan results into the web pages in `site/` |
| `scanner/readers/` | Custom readers for sites the general scanner can't read |
| `static/` | Stylesheet and the filter-button script |
| `.github/workflows/publish.yml` | The daily job on GitHub: Spotify → scan → build → publish |

`data/`, `site/` and `.spotify.json` are generated or private and not stored in git.

## Adding a place

Copy a `[[place]]` block in the right `sources/*.toml` file and fill it in. Give it a
`scan` URL if it has a page listing upcoming events. Push, and the site rebuilds in a
couple of minutes.

## How events are found

The scanner reads the event data many venue and ticketing sites embed for Google
(schema.org JSON-LD), and calendar feeds (`.ics`, found automatically on WordPress
venue sites). Sites without either show up as "no events found" in the **pages checked**
box at the bottom of each page; those need a small custom reader in `scanner/readers/`.
Some sites (Ronnie Scott's, Resident Advisor) refuse automated visits altogether.

Try a page before adding it:

    python3 scanner/scan.py --try https://venue.com/whats-on

If a page fails to load one day, its last results are kept. **New** badges mark events
first seen in the last 7 days; when a place is first added, what's already listed sets
the baseline and isn't marked New.

## Spotify: "For you"

`spotify.py` collects your top artists (last 4 weeks, 6 months, year), the artists you
follow, your Liked Songs and recent plays, and scores each artist. Events whose title or
line-up names one of them get a ♫ badge and go in **For you** at the top of the page:
gold = artists you play most, purple = others you listen to. One-word artist names only
count when they stand alone as an act ("Bonobo (DJ set)"), not inside a title; add
false matches to `ignore = [...]` in `sources/music.toml`.

Only artists matching an actual event appear on the site (with why, e.g. "your #2, last 4
weeks"); the full list is never published or printed in the (public) GitHub logs.

**Connecting** (needs Spotify Premium, which Spotify requires of personal developer apps):

1. https://developer.spotify.com/dashboard → **Create app**. Any name; Redirect URI
   exactly `http://127.0.0.1:8888/callback`; tick **Web API**. Open its Settings for the
   Client ID and Client secret.
2. In Terminal: `cd ~/Dropbox/Hobbies_Website && python3 scanner/spotify_login.py`
   It asks for the two values, opens Spotify to approve, then prints three secrets.
3. Add them at https://github.com/anitsoga/funagogo/settings/secrets/actions
   (`SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `SPOTIFY_REFRESH_TOKEN`).

Spotify logins expire after **6 months**. When that happens the site keeps publishing
without the ranking, and the daily run turns red, so GitHub emails you. Repeat step 2 and
update `SPOTIFY_REFRESH_TOKEN`.

## Preview on this Mac

    python3 scanner/spotify.py  # optional: uses .spotify.json if you've connected
    python3 scanner/scan.py     # optional: fetch fresh events
    python3 scanner/build.py
    open site/index.html

Needs only Python 3.11+ (no packages).

## Publishing (one-time setup)

1. GitHub repo **Settings → Pages**: Source = **GitHub Actions**; Custom domain =
   `funagogo.com`; tick **Enforce HTTPS** once it is offered (can take up to a day).
2. GoDaddy → the domain's **DNS** page: delete the existing `A` records for `@`
   (GoDaddy's parking page) and add four `A` records for `@`:
   `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`;
   and set `www` to a `CNAME` pointing at `anitsoga.github.io`.
3. Recommended: verify the domain at github.com → your profile **Settings → Pages**
   (account level), so no one else's repo can use it.
4. Actions → **Scan and publish** → Run workflow.

The custom domain matters: without it, GitHub would publish this repo under the lab
site's domain (palmigianolab.com/funagogo), because the lab site owns the account's
default domain.

## Things to know

- The pages carry `noindex` and `robots.txt` blocks search engines, but the site is public
  to anyone with the link, and so is the repo (and its Actions logs).
- GitHub pauses scheduled jobs in a public repo after **60 days with no commits**; it emails
  a warning first. Any commit (or the "Run workflow" button) restarts it.
- To rerun without a commit: GitHub → Actions → **Scan and publish** → Run workflow.
