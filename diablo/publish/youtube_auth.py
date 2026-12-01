"""One-time helper: get a YouTube refresh token for Diablo. Run on your own PC (Windows/Mac/Linux):

    python -m diablo.publish.youtube_auth                      # asks for client id + secret
    python -m diablo.publish.youtube_auth client_secret.json   # or the JSON from Google Cloud

It opens Google's consent page in your browser, catches the reply on http://127.0.0.1:<random port>
and prints the refresh token once. Save it as the GitHub secret YT_REFRESH_TOKEN. Needs only `requests`.
Sign in as the account that owns the Let Agents Work channel (or pick the brand channel when asked).
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import http.server
import json
import os
import secrets
import sys
import urllib.parse
import webbrowser

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)
# Google refuses YouTube permissions in the same sign-in as Drive/Gmail, so those are a second login:
# `python youtube_auth.py --google` -> secret GOOGLE_REFRESH_TOKEN.
GOOGLE_SCOPES = (
    "https://www.googleapis.com/auth/drive.file",      # guide PDFs in Drive (only files Diablo creates)
    "https://www.googleapis.com/auth/gmail.send",      # emails you approved first (Testarossa, Carrera)
    "https://www.googleapis.com/auth/gmail.readonly",  # Carrera reads affiliate replies and payout emails
)


def load_client(path: str | None = None) -> tuple[str, str]:
    """Client id/secret from a downloaded client JSON, env vars YT_CLIENT_ID/YT_CLIENT_SECRET, or a prompt."""
    if path:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        c = data.get("installed") or data.get("web") or data
        return c["client_id"], c["client_secret"]
    cid = os.getenv("YT_CLIENT_ID") or input("OAuth client ID: ").strip()
    secret = os.getenv("YT_CLIENT_SECRET") or getpass.getpass("OAuth client secret (hidden): ").strip()
    return cid, secret


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def auth_url(client_id: str, redirect_uri: str, state: str, challenge: str, scopes: tuple = SCOPES) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(scopes), "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent",
    })


def exchange_code(client_id: str, client_secret: str, code: str, verifier: str, redirect_uri: str) -> dict:
    r = requests.post(TOKEN_URL, data={
        "client_id": client_id, "client_secret": client_secret, "code": code, "code_verifier": verifier,
        "grant_type": "authorization_code", "redirect_uri": redirect_uri,
    }, timeout=30)
    data = r.json()
    if r.status_code >= 400:
        raise RuntimeError(f"Token exchange failed: {data.get('error')}: {data.get('error_description')}")
    return data


def wait_for_code(server: http.server.HTTPServer, state: str) -> str:
    """Serve on the loopback port until Google redirects back with ?code=...&state=..."""
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" not in q and "error" not in q:
                self.send_response(404)
                self.end_headers()
                return
            ok = q.get("state", [""])[0] == state and "code" in q
            result.update(code=q.get("code", [""])[0] if ok else "", error=q.get("error", ["state mismatch"])[0])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Done. You can close this tab and go back to the terminal." if ok else "Sign-in failed. Check the terminal."
            self.wfile.write(f"<html><body style='font-family:sans-serif'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *args):  # keep the terminal quiet
            pass

    server.RequestHandlerClass = Handler
    while not result:
        server.handle_request()
    if not result.get("code"):
        raise RuntimeError(f"Google did not return a code: {result.get('error')}")
    return result["code"]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    google = "--google" in argv or "--gmail" in argv
    scopes = GOOGLE_SCOPES if google else SCOPES
    secret_name = "GOOGLE_REFRESH_TOKEN" if google else "YT_REFRESH_TOKEN"
    argv = [a for a in argv if not a.startswith("--")]
    client_id, client_secret = load_client(argv[0] if argv else None)
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}"
    state = secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    url = auth_url(client_id, redirect_uri, state, challenge, scopes)

    print("\nOpening Google sign-in in your browser. If it does not open, paste this link into it:\n")
    print(url + "\n")
    print("Sign in with the Google account that owns the YouTube channel, choose the Let Agents Work")
    print("channel if asked, and allow all permissions. (\"Google hasn't verified this app\" -> Advanced ->")
    print("Go to ... is fine: it is your own app.)\n")
    webbrowser.open(url)
    try:
        code = wait_for_code(server, state)
    finally:
        server.server_close()
    tokens = exchange_code(client_id, client_secret, code, verifier, redirect_uri)
    refresh = tokens.get("refresh_token")
    if not refresh:
        print("No refresh token came back. Remove the app at https://myaccount.google.com/permissions and run again.")
        return 1
    granted = set(tokens.get("scope", "").split())
    missing = [s for s in scopes if s not in granted]
    if missing:
        print("Warning: these permissions were not granted (tick every box next time):", ", ".join(missing))
    print(f"\n=== {secret_name} (shown once; copy it now) ===\n")
    print(refresh)
    print("\nSave it on GitHub: repo -> Settings -> Secrets and variables -> Actions -> New repository secret,")
    print(f"name {secret_name}. Do not share the token with anyone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
