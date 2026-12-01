"""Meta Graph API helpers: token setup and GET requests."""
from __future__ import annotations

import time

import requests

from .config import env, set_env_values, settings


def access_token() -> str:
    """The Page token never expires, so it is used first; the 60-day user token is the fallback."""
    return env("META_PAGE_TOKEN", required=False) or env("META_USER_TOKEN")


def base_url() -> str:
    return f"https://graph.facebook.com/{settings()['meta']['graph_version']}"


class GraphError(RuntimeError):
    def __init__(self, status: int, payload: dict):
        self.status = status
        self.payload = payload
        err = payload.get("error", {}) if isinstance(payload, dict) else {}
        detail = ", ".join(f"{k}={err[k]}" for k in ("code", "error_subcode", "type", "error_user_title") if err.get(k))
        super().__init__(f"Graph API {status}: {err.get('message', payload)}" + (f" ({detail})" if detail else ""))


def get(path: str, params: dict | None = None, token: str | None = None, retries: int = 3) -> dict:
    params = dict(params or {})
    params["access_token"] = token or access_token()
    for attempt in range(retries):
        try:
            r = requests.get(f"{base_url()}/{path.lstrip('/')}", params=params, timeout=60)
        except requests.RequestException as e:  # timeouts and dropped connections: wait and retry
            if attempt == retries - 1:
                raise GraphError(0, {"error": {"message": f"network: {e}"}})
            time.sleep(2 ** attempt * 5)
            continue
        if r.status_code < 500 and r.status_code != 429:
            break
        time.sleep(2 ** attempt * 5)
    data = r.json()
    if r.status_code >= 400 or "error" in data:
        raise GraphError(r.status_code, data)
    return data


def setup_tokens(page_name: str = "Let Agents Work", save: bool = True) -> dict:
    """Exchange the short-lived Explorer token for long-lived ones and save them to .env."""
    app_id = env("META_APP_ID")
    if not app_id.isdigit():
        raise RuntimeError("META_APP_ID should be only digits: the App ID from developers.facebook.com "
                           "-> your app -> App settings -> Basic (not the Instagram app ID or the app name).")
    secret = env("META_APP_SECRET")
    short = env("META_SHORT_LIVED_TOKEN")

    r = requests.get(
        f"{base_url()}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": secret,
            "fb_exchange_token": short,
        },
        timeout=60,
    )
    data = r.json()
    if "access_token" not in data:
        raise GraphError(r.status_code, data)
    user_token = data["access_token"]

    pages = get(
        "me/accounts",
        {"fields": "name,access_token,instagram_business_account{id,username}"},
        token=user_token,
    ).get("data", [])
    if not pages:
        # Pages owned through a Business portfolio don't always show in me/accounts.
        try:
            for biz in get("me/businesses", {"fields": "name"}, token=user_token).get("data", []):
                pages += get(f"{biz['id']}/owned_pages",
                             {"fields": "name,access_token,instagram_business_account{id,username}"},
                             token=user_token).get("data", [])
        except GraphError:
            pass
    pages = [p for p in pages if p.get("access_token")] or pages
    if not pages:
        try:
            granted = sorted(x["permission"] for x in get("me/permissions", token=user_token).get("data", [])
                             if x.get("status") == "granted")
        except GraphError:
            granted = []
        raise RuntimeError(
            "No Facebook Pages came back for this token. Permissions granted: "
            + (", ".join(granted) or "none") + ". In Graph API Explorer, regenerate the token and in the Facebook "
            "popup choose 'Edit settings' and tick the Let Agents Work Page and the @letagentswork account.")
    page = next((p for p in pages if p.get("name") == page_name), pages[0])
    ig = page.get("instagram_business_account")
    if not ig:
        raise RuntimeError(
            f"The Page '{page['name']}' has no linked Instagram account. Link it in Page settings > Linked accounts."
        )

    values = {
        "META_USER_TOKEN": user_token,
        "META_PAGE_TOKEN": page["access_token"],
        "IG_USER_ID": ig["id"],
        "META_SHORT_LIVED_TOKEN": "",
    }
    if save:
        set_env_values(values)
    return {"page": page["name"], "instagram": ig.get("username"), "ig_user_id": ig["id"], "tokens": values}


def diagnose() -> dict:
    """Which permissions do our tokens carry, and how many followers do we have? (never prints tokens)"""
    out = {}
    for name in ("META_USER_TOKEN", "META_PAGE_TOKEN"):
        tok = env(name, required=False)
        if not tok:
            continue
        try:
            dbg = get("debug_token", {"input_token": tok}, token=f"{env('META_APP_ID')}|{env('META_APP_SECRET')}").get("data", {})
            out[name] = {"valid": dbg.get("is_valid"), "type": dbg.get("type"), "expires_at": dbg.get("expires_at"),
                         "scopes": sorted(dbg.get("scopes", []))}
        except GraphError as e:
            out[name] = {"error": str(e)}
    try:
        out["account"] = get(env("IG_USER_ID"), {"fields": "username,followers_count,follows_count,media_count"})
    except GraphError as e:
        out["account"] = {"error": str(e)}
    return out
