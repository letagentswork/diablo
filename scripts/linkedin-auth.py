"""Connect Diablo to the owner's LinkedIn profile (official "Share on LinkedIn" + "Sign In with LinkedIn using
OpenID Connect" products). Run on the owner's PC, from the diablo folder:

    python scripts/linkedin-auth.py

First time: it asks for the app's Client ID and Client Secret (the secret is typed hidden) and keeps them only in
~/.diablo/linkedin_app.json on this PC. Then the browser opens LinkedIn, you click Allow, and the script saves
three GitHub secrets with `gh` (never printed): LINKEDIN_TOKEN, LINKEDIN_PERSON_URN, LINKEDIN_TOKEN_EXPIRES.
LinkedIn tokens last 60 days; Diablo reminds you 10 and 3 days before. Re-running takes one click.
Redirect URL to add in the app's Auth tab: http://localhost:8765/callback
"""
from __future__ import annotations

import getpass
import json
import secrets
import subprocess
import sys
import threading
import webbrowser
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

REPO = "letagentswork/diablo"
PORT = 8765
REDIRECT = f"http://localhost:{PORT}/callback"
SCOPES = "openid profile w_member_social"
APP_FILE = Path.home() / ".diablo" / "linkedin_app.json"


def app() -> dict:
    if APP_FILE.exists():
        return json.loads(APP_FILE.read_text(encoding="utf-8"))
    print("LinkedIn developer app -> Auth tab. Copy the two values from there.")
    cid = input("Client ID: ").strip()
    sec = getpass.getpass("Client Secret (hidden while you type/paste): ").strip()
    if not (cid and sec):
        sys.exit("Both values are needed.")
    APP_FILE.parent.mkdir(parents=True, exist_ok=True)
    APP_FILE.write_text(json.dumps({"client_id": cid, "client_secret": sec}), encoding="utf-8")
    return {"client_id": cid, "client_secret": sec}


def wait_for_code(state: str) -> str:
    got: dict = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlparse(self.path).query)
            ok = q.get("state", [""])[0] == state and "code" in q
            got.update(code=q.get("code", [""])[0] if ok else "", error=q.get("error_description", q.get("error", [""]))[0])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Done. You can close this tab and go back to the window." if ok else "Something went wrong; see the window."
            self.wfile.write(f"<h2 style='font-family:sans-serif'>{msg}</h2>".encode())

        def log_message(self, *a):  # quiet
            pass

    srv = HTTPServer(("localhost", PORT), H)
    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()
    t.join(timeout=300)
    srv.server_close()
    if not got.get("code"):
        sys.exit(f"LinkedIn didn't send a sign-in code ({got.get('error') or 'timed out after 5 minutes'}).")
    return got["code"]


def post_form(url: str, data: dict) -> dict:
    req = Request(url, data=urlencode(data).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def get_json(url: str, token: str) -> dict:
    with urlopen(Request(url, headers={"Authorization": f"Bearer {token}"}), timeout=30) as r:
        return json.loads(r.read())


def gh_secret(name: str, value: str) -> None:
    r = subprocess.run(["gh", "secret", "set", name, "-R", REPO], input=value, text=True, capture_output=True)
    if r.returncode:
        sys.exit(f"`gh secret set {name}` failed: {r.stderr.strip()[:300]}\n"
                 "Check `gh auth status`: the letagentswork account must be active (gh auth switch).")


def main() -> None:
    a = app()
    state = secrets.token_urlsafe(16)
    url = "https://www.linkedin.com/oauth/v2/authorization?" + urlencode(
        {"response_type": "code", "client_id": a["client_id"], "redirect_uri": REDIRECT, "state": state,
         "scope": SCOPES})
    print("Opening LinkedIn in your browser. Sign in if asked, then click Allow.")
    webbrowser.open(url)
    code = wait_for_code(state)
    try:
        tok = post_form("https://www.linkedin.com/oauth/v2/accessToken", {
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "client_id": a["client_id"], "client_secret": a["client_secret"]})
    except Exception as e:  # noqa: BLE001
        sys.exit(f"LinkedIn refused the sign-in code ({e}). If you changed the app's secret, delete {APP_FILE} "
                 "and run this again.")
    access = tok["access_token"]
    sub = get_json("https://api.linkedin.com/v2/userinfo", access)["sub"]
    expires = (date.today() + timedelta(seconds=int(tok.get("expires_in", 5184000)))).isoformat()
    gh_secret("LINKEDIN_TOKEN", access)
    gh_secret("LINKEDIN_PERSON_URN", f"urn:li:person:{sub}")
    gh_secret("LINKEDIN_TOKEN_EXPIRES", expires)
    print(f"✅ Connected. Diablo can post approved drafts to your profile until {expires}.")
    print("He'll remind you on Telegram 10 and 3 days before; then just run this script again.")


if __name__ == "__main__":
    main()
