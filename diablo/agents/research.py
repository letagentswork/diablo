"""Research agent: pull competitors' recent reels and find the 10x outliers.

Uses Instagram's free Business Discovery API, which returns other professional
accounts' recent media with view_count, like_count and comments_count.
"""
from __future__ import annotations

import csv
import logging
import statistics

from .. import meta
from ..config import ROOT, settings
from ..db import connect, now

log = logging.getLogger("diablo.research")

MEDIA_FIELDS = (
    "id,caption,media_type,media_product_type,permalink,timestamp,"
    "like_count,comments_count,view_count,media_url"
)


def load_competitors() -> list[str]:
    path = ROOT / settings()["research"]["competitors_file"]
    with open(path, encoding="utf-8") as f:
        return [row["handle"].strip().lstrip("@") for row in csv.DictReader(f) if row.get("handle")]


def fetch_account(username: str, limit: int) -> dict:
    ig_user_id = meta.env("IG_USER_ID")
    fields = (
        f"business_discovery.username({username})"
        f"{{username,followers_count,media_count,media.limit({limit}){{{MEDIA_FIELDS}}}}}"
    )
    data = meta.get(ig_user_id, {"fields": fields})
    return data.get("business_discovery", {})


def is_reel(post: dict) -> bool:
    return post.get("media_product_type") == "REELS" or post.get("media_type") == "VIDEO"


def score_posts(posts: list[dict], multiplier: float, min_views: int, min_reels: int) -> list[dict]:
    """Mark each reel with the account median and its multiple of it.

    Falls back to likes when an account's reels carry no view counts.
    """
    reels = [p for p in posts if is_reel(p)]
    metric = "view_count" if sum(1 for p in reels if p.get("view_count")) >= min_reels else "like_count"
    values = [p.get(metric) or 0 for p in reels if p.get(metric)]
    if len(values) < min_reels:
        for p in reels:
            p.update(account_median=None, multiplier=None, is_outlier=False, metric=metric)
        return reels
    median = statistics.median(values) or 1
    floor = min_views if metric == "view_count" else min_views // 50
    for p in reels:
        value = p.get(metric) or 0
        mult = value / median
        p.update(
            account_median=median,
            multiplier=round(mult, 2),
            is_outlier=mult >= multiplier and value >= floor,
            metric=metric,
        )
    return reels


def run(usernames: list[str] | None = None) -> list[dict]:
    cfg = settings()["research"]
    usernames = usernames or load_competitors()
    outliers: list[dict] = []
    with connect() as db:
        for username in usernames:
            try:
                account = fetch_account(username, cfg["reels_per_account"])
            except meta.GraphError as e:
                log.warning("Skipping @%s: %s", username, e)
                continue
            posts = account.get("media", {}).get("data", [])
            scored = score_posts(
                posts, cfg["outlier_multiplier"], cfg["min_outlier_views"], cfg["min_reels_for_median"]
            )
            for p in scored:
                db.execute(
                    """INSERT INTO competitor_posts
                       (media_id, username, permalink, caption, media_type, product_type, media_url,
                        posted_at, views, likes, comments, account_median, multiplier, is_outlier, fetched_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(media_id) DO UPDATE SET
                         views=excluded.views, likes=excluded.likes, comments=excluded.comments,
                         account_median=excluded.account_median, multiplier=excluded.multiplier,
                         is_outlier=MAX(competitor_posts.is_outlier, excluded.is_outlier),
                         media_url=COALESCE(excluded.media_url, competitor_posts.media_url),
                         fetched_at=excluded.fetched_at""",
                    (
                        p["id"], username, p.get("permalink"), p.get("caption"), p.get("media_type"),
                        p.get("media_product_type"), p.get("media_url"), p.get("timestamp"),
                        p.get("view_count"), p.get("like_count"), p.get("comments_count"),
                        p.get("account_median"), p.get("multiplier"), int(bool(p.get("is_outlier"))), now(),
                    ),
                )
                if p.get("is_outlier"):
                    outliers.append({**p, "username": username})
            log.info("@%s: %d reels, %d outliers", username, len(scored), sum(1 for p in scored if p.get("is_outlier")))
    return outliers
