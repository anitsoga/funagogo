#!/usr/bin/env python3
"""Connect the site to your Spotify account. Run on your Mac, in Terminal:

    cd ~/Dropbox/Hobbies_Website && python3 scanner/spotify_login.py

Run it once now, and again when the site says Spotify needs reconnecting
(Spotify logins expire after 6 months).

Before the first run, create a Spotify app (needs Spotify Premium):
  https://developer.spotify.com/dashboard -> Create app
    App name / description: anything (e.g. funagogo)
    Redirect URI: http://127.0.0.1:8888/callback   (exactly this)
    Which API: Web API
  then open the app's Settings to find the Client ID and Client secret.
"""
from __future__ import annotations

import getpass
import http.server
import json
import secrets
import sys
import urllib.parse
import webbrowser
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import spotify  # noqa: E402

REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "user-top-read user-follow-read user-read-recently-played user-library-read"


def wait_for_callback(auth_url: str, state: str) -> str:
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urllib.parse.urlparse(self.path)
            if parts.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            result.update({k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()})
            ok = "code" in result and result.get("state") == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Spotify is connected. You can close this tab." if ok else "That didn't work; see the Terminal."
            self.wfile.write(f"<p style='font:20px system-ui;margin:40px'>{msg}</p>".encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
    print("Opening Spotify in your browser: click Agree there.")
    webbrowser.open(auth_url)
    while "code" not in result and "error" not in result:
        server.handle_request()
    server.server_close()
    if "error" in result or result.get("state") != state:
        sys.exit(f"Spotify login failed: {result.get('error', 'unexpected reply')}")
    return result["code"]


def main() -> None:
    creds = json.loads(spotify.LOCAL_CREDS.read_text()) if spotify.LOCAL_CREDS.exists() else {}
    if not creds.get("client_id"):
        creds["client_id"] = input("Spotify app Client ID: ").strip()
    if not creds.get("client_secret"):
        creds["client_secret"] = getpass.getpass("Spotify app Client secret (typing is hidden): ").strip()

    state = secrets.token_urlsafe(16)
    code = wait_for_callback("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": creds["client_id"], "response_type": "code", "redirect_uri": REDIRECT,
        "scope": SCOPES, "state": state, "show_dialog": "true"}), state)
    tok = spotify.token_request(creds, {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT})
    creds["refresh_token"] = tok["refresh_token"]
    creds["connected_on"] = date.today().isoformat()
    spotify.write_local(creds)

    artists = spotify.main()
    if artists:
        print("\nTop of your list:", ", ".join(a["name"] for a in artists[:10]))
    print(f"""
Connected. The login lasts until about {date.today() + timedelta(days=180):%-d %B %Y}.

Last step: give the same login to GitHub, so the daily update can use it.
On https://github.com/anitsoga/funagogo/settings/secrets/actions click
"New repository secret" three times (or "Update" if they already exist):

  Name: SPOTIFY_CLIENT_ID      Value: {creds['client_id']}
  Name: SPOTIFY_CLIENT_SECRET  Value: {creds['client_secret']}
  Name: SPOTIFY_REFRESH_TOKEN  Value: {creds['refresh_token']}

(These are also saved in .spotify.json in this folder, which is kept out of git.)
""")


if __name__ == "__main__":
    main()
