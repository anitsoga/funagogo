# funagogo

A small personal "what's on in London" site that shows only the things its owner is likely
to love. Every morning a GitHub Actions job checks a few dozen venues, cinemas and gig
guides, ranks what it finds against a taste profile, and republishes the site.

## The pages

| Page | What gets on it |
|---|---|
| Classical | Concerts whose programme includes favourite composers or performers |
| Jazz & blues | Gigs by favourite or similar artists, plus a short list of legends (and tributes to them) |
| Night out | Club nights with favourite or similar DJs |
| Guaranteed greatness | The surest gigs from the four music pages |
| Theatre | A curated list of plays with great reviews or notable casts, plus the Almeida's and Hampstead Theatre's own programmes (no musicals, nothing whose content warnings show violence) |
| Movies | Independent cinemas' programmes, plus new releases with strong reviews |
| Other gigs | Any other favourite artist playing in London |
| New | Picks first seen in the last week |

## How it works

| File | What it does |
|---|---|
| `sources/taste.toml` | Favourite composers, performers and artists; thresholds |
| `sources/<page>.toml` | The venues checked for each page, or curated entries |
| `scanner/spotify.py` | Optional: reads listening history from the Spotify Web API |
| `scanner/spotify_login.py` | One-time Spotify authorisation (run locally) |
| `scanner/apple_music.py` | Optional: reads the Music app's library on a Mac (run locally) |
| `scanner/taste.py` | Combines Spotify, Apple Music, `taste.toml` and Deezer's related-artists data |
| `scanner/scan.py` | Visits every venue (`--try URL --reader NAME` tests one) |
| `scanner/readers/` | One small reader per website that needs one |
| `scanner/build.py` | Picks what matches and writes the static pages to `site/` |
| `static/` | Stylesheet, filter script and photographs (credits in `static/photos/credits.json`) |
| `.github/workflows/publish.yml` | The daily job: Spotify → taste → scan → build → publish |

Generated data (`data/`, `site/`) and local credentials (`.spotify.json`) are not stored in
the repository. Listening data is never published; only artists matching a listed event
appear on the site.

Standard library Python 3.11+ only. To preview locally, from the repository folder:

    python3 scanner/taste.py && python3 scanner/scan.py
    python3 scanner/build.py
    open site/index.html

A full scan takes around 25 minutes because detail pages are fetched slowly and politely.

## Notes

- Some sites refuse automated visits; when a source can't be read, its last results are
  kept and it is flagged in the "sources" box at the bottom of each page.
- Spotify: create an app at developer.spotify.com (redirect URI
  `http://127.0.0.1:8888/callback`), run `python3 scanner/spotify_login.py`, and add the
  three printed values as repository secrets (`SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`,
  `SPOTIFY_REFRESH_TOKEN`). Authorisations expire after six months; the daily run then
  fails visibly as a reminder.
- Apple Music: run `python3 scanner/apple_music.py` on a Mac with the library in the Music
  app, and save the list it copies to the clipboard as the repository secret `APPLE_MUSIC`.
  Artists from it count as favourites but don't add "similar artists".
- Hosted on GitHub Pages with a custom domain. Scheduled jobs in public repositories pause
  after 60 days without commits; the "Run workflow" button restarts them.
- Photographs are used under the Unsplash and Pexels licences.
