"""LinkedIn personal profile post (phase 2, off by default).

"Share on LinkedIn" product (self-serve, free) grants w_member_social. We try the carousel as a PDF document
post (Documents API + Posts API, LinkedIn-Version header); if that is refused or there is no PDF we post text +
link through /v2/ugcPosts, which Share on LinkedIn documents. Company Page posting needs the Community
Management API (application + review) and is not built. Member post analytics need r_member_social (restricted).
"""
from __future__ import annotations

from pathlib import Path

from ...config import env, settings
from .base import PlatformError, clip, request

NAME = "linkedin"
LIMIT = 3000
SECRETS = ["LINKEDIN_TOKEN"]
API = "https://api.linkedin.com"


def missing() -> list[str]:
    return [] if env("LINKEDIN_TOKEN", required=False) else ["LINKEDIN_TOKEN"]


def _h(rest: bool = True) -> dict:
    h = {"Authorization": f"Bearer {env('LINKEDIN_TOKEN')}", "X-Restli-Protocol-Version": "2.0.0"}
    if rest:
        h["LinkedIn-Version"] = str(settings().get("chiron", {}).get("linkedin_version", "202610"))
    return h


def person() -> str:
    urn = env("LINKEDIN_PERSON_URN", required=False)
    if urn:
        return urn
    sub = request(NAME, "GET", f"{API}/v2/userinfo", headers=_h(False))["sub"]   # needs openid + profile scopes
    return f"urn:li:person:{sub}"


def _document(author: str, pdf: Path, text: str, title: str) -> dict:
    init = request(NAME, "POST", f"{API}/rest/documents?action=initializeUpload", headers=_h(),
                   json={"initializeUploadRequest": {"owner": author}})["value"]
    put = request(NAME, "PUT", init["uploadUrl"], raw=True, data=pdf.read_bytes(),
                  headers={"Authorization": _h()["Authorization"]})
    if put.status_code >= 400:
        raise PlatformError(NAME, put.status_code, put.text[:200])
    r = request(NAME, "POST", f"{API}/rest/posts", raw=True, headers=_h(), json={
        "author": author, "commentary": text, "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"media": {"title": clip(title, 100) or "Let Agents Work", "id": init["document"]}},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False})
    if r.status_code >= 400:
        raise PlatformError(NAME, r.status_code, r.text[:300])
    pid = r.headers.get("x-restli-id", "")
    return {"remote_id": pid, "url": f"https://www.linkedin.com/feed/update/{pid}/", "kind": "document"}


def _share(author: str, text: str, link: str | None) -> dict:
    content = {"shareCommentary": {"text": text}, "shareMediaCategory": "NONE"}
    if link:
        content.update(shareMediaCategory="ARTICLE", media=[{"status": "READY", "originalUrl": link}])
    r = request(NAME, "POST", f"{API}/v2/ugcPosts", raw=True, headers=_h(False), json={
        "author": author, "lifecycleState": "PUBLISHED",
        "specificContent": {"com.linkedin.ugc.ShareContent": content},
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"}})
    if r.status_code >= 400:
        raise PlatformError(NAME, r.status_code, r.text[:300])
    pid = r.headers.get("x-restli-id") or (r.json() if r.content else {}).get("id", "")
    return {"remote_id": pid, "url": f"https://www.linkedin.com/feed/update/{pid}/", "kind": "text"}


def post(video: Path | None, text: str, ctx: dict) -> dict:
    author, text = person(), clip(text, LIMIT)
    pdf = ctx.get("pdf")
    if pdf and Path(pdf).exists():
        try:
            return _document(author, Path(pdf), text, ctx.get("title") or "")
        except PlatformError as e:
            if e.status not in (401, 403, 422, 426):
                raise
    return _share(author, text, ctx.get("link"))


def metrics(remote_id: str) -> dict:
    return {}   # needs r_member_social / Community Management API
