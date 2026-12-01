"""Live Google Sheet: Diablo mirrors everything it knows into one spreadsheet after every run.

Tabs: Dashboard, Reels, Calendar, Followers, Comments, DMs, Lessons, Carousels & Stories,
Guides, Competitor outliers, Hook bank. Each sync rewrites the tabs from Diablo's database, so the
sheet is always a faithful copy (edit settings, not the sheet: edits there are overwritten).

Auth: a Google Cloud service account (free). Secrets: GOOGLE_SA_JSON (the key file's JSON) and
SHEET_ID (from the sheet URL). Share the sheet with the service account's email as Editor.
"""
from __future__ import annotations

import base64
import json
import logging
import time

import requests

from .. import db as dbmod
from ..config import env, settings

log = logging.getLogger("diablo.sheets")
API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPE = "https://www.googleapis.com/auth/spreadsheets"
_token: dict = {}

# tab -> SQL (column aliases become the header row). Missing tables are skipped.
TABS: dict[str, str] = {
    "Reels": """SELECT r.id AS "Reel", substr(r.created_at,1,16) AS "Created", r.status AS "Status",
        json_extract(r.script_json,'$.title') AS "Title", r.keyword AS "Keyword",
        json_extract(r.production_json,'$.theme') AS "Theme",
        json_extract(r.script_json,'$.hook') AS "Hook",
        round(json_extract(r.production_json,'$.duration'),1) AS "Seconds",
        substr(r.posted_at,1,16) AS "Posted (UTC)",
        CASE WHEN r.yt_video_id IS NOT NULL THEN 'https://youtube.com/shorts/'||r.yt_video_id END AS "YouTube",
        json_extract(r.insights_json,'$.permalink') AS "Instagram",
        json_extract(r.insights_json,'$.views') AS "IG views", json_extract(r.insights_json,'$.reach') AS "Reach",
        json_extract(r.insights_json,'$.likes') AS "Likes", json_extract(r.insights_json,'$.comments') AS "Comments",
        json_extract(r.insights_json,'$.saved') AS "Saves", json_extract(r.insights_json,'$.shares') AS "Shares",
        json_extract(r.insights_json,'$.youtube.views') AS "YT views",
        round(json_extract(r.insights_json,'$.score'),0) AS "Score",
        (SELECT url FROM guide_pages g WHERE g.reel_id=r.id) AS "Guide"
        FROM reels r WHERE r.parent_id IS NULL ORDER BY r.id DESC""",
    "Calendar": """SELECT date AS "Date", slot_time AS "Time (IST)", format AS "Format", platforms AS "Platforms",
        theme AS "Theme", topic AS "Topic", angle AS "Angle", status AS "Status", reel_id AS "Reel", extra_id AS "Extra"
        FROM calendar ORDER BY date, slot_time""",
    "Followers": """SELECT date AS "Date", instagram AS "Instagram", youtube AS "YouTube", posts AS "Posts"
        FROM follower_history ORDER BY date""",
    "Comments": """SELECT substr(created_at,1,16) AS "When", platform AS "Platform", reel_id AS "Reel",
        username AS "User", text AS "Comment", matched_keyword AS "Keyword", replied AS "Replied",
        dm_sent AS "DM sent", error AS "Error" FROM engagements ORDER BY created_at DESC""",
    "DMs": """SELECT username AS "User", keyword AS "Keyword", reel_id AS "Reel", substr(first_contact_at,1,16) AS "First contact",
        substr(last_user_msg_at,1,16) AS "Last message", pdf_sent AS "Guide link sent", greeted AS "Welcomed"
        FROM dm_threads ORDER BY last_user_msg_at DESC""",
    "Lessons": """SELECT substr(created_at,1,10) AS "Date", lesson AS "Lesson", reel_id AS "Best example (reel)"
        FROM lessons ORDER BY id DESC""",
    "Carousels & Stories": """SELECT id AS "Id", reel_id AS "Reel", kind AS "Kind", status AS "Status",
        substr(due_at,1,16) AS "Due (UTC)", ig_media_ids AS "Instagram ids", substr(created_at,1,16) AS "Created"
        FROM extras ORDER BY id DESC""",
    "Guides": """SELECT g.reel_id AS "Reel", g.keyword AS "Keyword", g.provider AS "Host", g.url AS "Link",
        d.view_url AS "PDF on Drive", substr(g.published_at,1,16) AS "Published"
        FROM guide_pages g LEFT JOIN drive_pdfs d ON d.reel_id=g.reel_id ORDER BY g.reel_id DESC""",
    "Competitor outliers": """SELECT username AS "Account", views AS "Views", likes AS "Likes", comments AS "Comments",
        round(multiplier,1) AS "x median", substr(posted_at,1,10) AS "Posted", permalink AS "Link",
        substr(replace(caption, char(10), ' '),1,140) AS "Caption"
        FROM competitor_posts WHERE is_outlier=1 ORDER BY multiplier DESC LIMIT 300""",
    "Hook bank": """SELECT hook_text AS "Hook", hook_type AS "Type", username AS "From", views AS "Views",
        round(multiplier,1) AS "x median", source AS "Source", used_count AS "Used" FROM hooks ORDER BY multiplier DESC""",
}


def enabled() -> bool:
    return bool(env("GOOGLE_SA_JSON", required=False) and env("SHEET_ID", required=False))


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def access_token() -> str:
    """Service-account JWT -> OAuth access token (cached ~55 min)."""
    if _token.get("exp", 0) > time.time() + 60:
        return _token["value"]
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    sa = json.loads(env("GOOGLE_SA_JSON"))
    now = int(time.time())
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64(json.dumps({"iss": sa["client_email"], "scope": SCOPE, "aud": sa["token_uri"],
                              "iat": now, "exp": now + 3600}).encode())
    key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
    sig = key.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    r = requests.post(sa["token_uri"], data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                             "assertion": f"{header}.{claims}.{_b64(sig)}"}, timeout=30)
    r.raise_for_status()
    _token.update(value=r.json()["access_token"], exp=now + 3300)
    return _token["value"]


def _req(method: str, url: str, **kw) -> dict:
    r = requests.request(method, url, headers={"Authorization": f"Bearer {access_token()}"}, timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"Sheets {r.status_code}: {r.text[:300]}")
    return r.json() if r.content else {}


def _rows(conn, sql: str) -> list[list]:
    cur = conn.execute(sql)
    head = [d[0] for d in cur.description]
    return [head] + [["" if v is None else v for v in row] for row in cur.fetchall()]


def _count(conn, sql: str, *args) -> int:
    try:
        return conn.execute(sql, args).fetchone()[0] or 0
    except Exception:  # noqa: BLE001 (table not there yet)
        return 0


def dashboard_rows(conn) -> list[list]:
    """The Dashboard tab as a fixed grid (the design and charts point at these exact cells)."""
    pace: dict = {}
    line = "Goal tracking starts after the first daily follower count."
    try:
        from ..agents import goal

        pace = goal.pace()
        line = goal.daily_line(pace)
    except Exception as e:  # noqa: BLE001
        line = f"Goal not available yet: {e}"
    month = dbmod.now()[:7]
    rows = [
        ["LET AGENTS WORK · DIABLO HQ"],
        [f"Updated {dbmod.now()[:16].replace('T', ' ')} UTC · Diablo refreshes this every 30 minutes"],
        [],
        ["FOLLOWERS", "TARGET", "NEEDED / DAY", "DAYS LEFT", "REELS POSTED", "TO APPROVE"],
        [pace.get("current", ""), pace.get("target", ""), pace.get("needed_per_day", ""), pace.get("days_left", ""),
         _count(conn, "SELECT COUNT(*) FROM reels WHERE status='posted'"),
         _count(conn, "SELECT COUNT(*) FROM reels WHERE status IN ('awaiting_approval','rendered','needs_review') AND parent_id IS NULL")],
        [],
        [line],
        [],
        ["CONTENT THIS MONTH", "Planned", "Approved", "Posted", "Total"],
    ]
    for fmt, label in (("reel", "Reels"), ("carousel", "Carousels"), ("story", "Stories")):
        c = {st: _count(conn, f"SELECT COUNT(*) FROM calendar WHERE format=? AND substr(date,1,7)=? AND status IN ({','.join('?' * len(v))})",
                         fmt, month, *v)
             for st, v in {"planned": ("planned", "making", "awaiting_approval"), "approved": ("approved",), "posted": ("posted",)}.items()}
        rows.append([label, c["planned"], c["approved"], c["posted"], c["planned"] + c["approved"] + c["posted"]])
    rows += [
        [],
        ["ACTIVITY", "Total"],
        ["Reels made", _count(conn, "SELECT COUNT(*) FROM reels WHERE parent_id IS NULL")],
        ["Guides published", _count(conn, "SELECT COUNT(*) FROM guide_pages")],
        ["Comments answered by Diablo", _count(conn, "SELECT COUNT(*) FROM engagements")],
        ["Guide links sent by Diablo", _count(conn, "SELECT COUNT(*) FROM dm_threads WHERE pdf_sent=1")],
        ["Lessons learned", _count(conn, "SELECT COUNT(*) FROM lessons")],
        ["Competitor outliers found", _count(conn, "SELECT COUNT(*) FROM competitor_posts WHERE is_outlier=1")],
    ]
    return rows


# ---------------------------------------------------------------- design (brand look, charts)

DESIGN_VERSION = "3"
INK, MINT, PINK, CREAM, WHITE, DIM = "#0A0A0A", "#3DFFB3", "#FF3D7F", "#F6F4EE", "#FFFFFF", "#8B877D"
FONT = "Space Grotesk"
WIDTHS = {
    "Reels": [50, 120, 125, 260, 90, 70, 320, 70, 130, 230, 230, 80, 70, 60, 80, 60, 60, 80, 60, 290],
    "Calendar": [95, 85, 85, 140, 70, 260, 380, 130, 55, 55],
    "Followers": [110, 100, 100, 70],
    "Comments": [125, 85, 55, 130, 320, 85, 70, 70, 220],
    "DMs": [130, 90, 55, 140, 140, 120, 85],
    "Lessons": [100, 620, 150],
    "Carousels & Stories": [50, 55, 85, 125, 135, 220, 135],
    "Guides": [55, 95, 95, 380, 360, 135],
    "Competitor outliers": [150, 95, 85, 95, 85, 100, 320, 520],
    "Hook bank": [440, 130, 150, 95, 85, 110, 60],
}
WRAP = {"Reels": [3, 6], "Comments": [4], "Lessons": [1], "Hook bank": [0]}
STATUS_COL = {"Reels": 2, "Calendar": 7, "Carousels & Stories": 3}
STATUS_COLORS = [  # (values, background)
    (["posted"], "#C9FFE9"), (["approved"], "#D6E9FF"),
    (["awaiting_approval", "rendered", "needs_review", "making"], "#FFF1C2"),
    (["rejected", "failed", "skipped"], "#FFD3E1"),
]
NUMBER_COLS = {"Reels": range(11, 19), "Followers": range(1, 4), "Competitor outliers": range(1, 4)}


def _rgb(hexcolor: str) -> dict:
    h = hexcolor.lstrip("#")
    return {"red": int(h[0:2], 16) / 255, "green": int(h[2:4], 16) / 255, "blue": int(h[4:6], 16) / 255}


def _rng(sid: int, r0=None, r1=None, c0=None, c1=None) -> dict:
    out = {"sheetId": sid}
    for k, v in (("startRowIndex", r0), ("endRowIndex", r1), ("startColumnIndex", c0), ("endColumnIndex", c1)):
        if v is not None:
            out[k] = v
    return out


def _fmt(sid, r0, r1, c0, c1, fmt: dict, fields: str) -> dict:
    return {"repeatCell": {"range": _rng(sid, r0, r1, c0, c1), "cell": {"userEnteredFormat": fmt}, "fields": fields}}


def _text(size=10, bold=False, color=INK) -> dict:
    return {"fontFamily": FONT, "fontSize": size, "bold": bold, "foregroundColor": _rgb(color)}


def _chart(sid: int, spec: dict, anchor_sheet: int, row: int, col: int, w: int, h: int) -> dict:
    return {"addChart": {"chart": {"spec": spec, "position": {"overlayPosition": {
        "anchorCell": {"sheetId": anchor_sheet, "rowIndex": row, "columnIndex": col}, "widthPixels": w, "heightPixels": h}}}}}


def _series(sid, col, r1=1000, color=None, target="LEFT_AXIS") -> dict:
    s = {"series": {"sourceRange": {"sources": [_rng(sid, 0, r1, col, col + 1)]}}, "targetAxis": target}
    if color:
        s["colorStyle"] = {"rgbColor": _rgb(color)}
    return s


def design_requests(meta: dict) -> list[dict]:
    """Every formatting request for the whole spreadsheet, from a clean slate."""
    sheets = {s["properties"]["title"]: s for s in meta.get("sheets", [])}
    ids = {t: s["properties"]["sheetId"] for t, s in sheets.items()}
    req: list[dict] = []
    # clean slate: old charts, bandings, conditional formats, merges
    for t, s in sheets.items():
        req += [{"deleteEmbeddedObject": {"objectId": c["chartId"]}} for c in s.get("charts", [])]
        req += [{"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}} for b in s.get("bandedRanges", [])]
        req += [{"deleteConditionalFormatRule": {"sheetId": ids[t], "index": 0}} for _ in s.get("conditionalFormats", [])]
        req.append({"unmergeCells": {"range": _rng(ids[t])}})
    # whole spreadsheet: brand font everywhere
    for t, sid in ids.items():
        req.append(_fmt(sid, None, None, None, None, {"textFormat": _text(10), "verticalAlignment": "MIDDLE",
                                                       "wrapStrategy": "CLIP"}, "userEnteredFormat(textFormat,verticalAlignment,wrapStrategy)"))
        req.append({"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"hideGridlines": True},
                                                             "tabColorStyle": {"rgbColor": _rgb(MINT if t == "Dashboard" else INK)}},
                                              "fields": "gridProperties.hideGridlines,tabColorStyle"}})
    # data tabs
    for t, widths in WIDTHS.items():
        if t not in ids:
            continue
        sid = ids[t]
        req.append({"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1}},
                                              "fields": "gridProperties.frozenRowCount"}})
        req.append(_fmt(sid, 0, 1, 0, len(widths), {"backgroundColor": _rgb(INK), "textFormat": _text(10, True, MINT),
                                                    "horizontalAlignment": "LEFT", "verticalAlignment": "MIDDLE"},
                        "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment)"))
        req.append({"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                                                  "properties": {"pixelSize": 36}, "fields": "pixelSize"}})
        for i, w in enumerate(widths):
            req.append({"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                                      "properties": {"pixelSize": w}, "fields": "pixelSize"}})
        req.append({"addBanding": {"bandedRange": {"range": _rng(sid, 0, None, 0, len(widths)), "rowProperties": {
            "headerColorStyle": {"rgbColor": _rgb(INK)}, "firstBandColorStyle": {"rgbColor": _rgb(WHITE)},
            "secondBandColorStyle": {"rgbColor": _rgb(CREAM)}}}}})
        for c in WRAP.get(t, []):
            req.append(_fmt(sid, 1, None, c, c + 1, {"wrapStrategy": "WRAP"}, "userEnteredFormat.wrapStrategy"))
        for c in NUMBER_COLS.get(t, []):
            req.append(_fmt(sid, 1, None, c, c + 1, {"numberFormat": {"type": "NUMBER", "pattern": "#,##0"},
                                                     "horizontalAlignment": "RIGHT"},
                            "userEnteredFormat(numberFormat,horizontalAlignment)"))
        if t in STATUS_COL:
            c = STATUS_COL[t]
            for values, bg in STATUS_COLORS:
                formula = "=OR(" + ",".join(f'${chr(65 + c)}2="{v}"' for v in values) + ")"
                req.append({"addConditionalFormatRule": {"index": 0, "rule": {
                    "ranges": [_rng(sid, 1, None, 0, len(widths))],
                    "booleanRule": {"condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": formula}]},
                                    "format": {"backgroundColor": _rgb(bg)}}}}})
    # dashboard
    if "Dashboard" in ids:
        d = ids["Dashboard"]
        for i, w in enumerate([190, 130, 130, 130, 140, 130, 30, 120]):
            req.append({"updateDimensionProperties": {"range": {"sheetId": d, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                                      "properties": {"pixelSize": w}, "fields": "pixelSize"}})
        req += [
            _fmt(d, 0, 30, 0, 8, {"backgroundColor": _rgb(CREAM)}, "userEnteredFormat.backgroundColor"),
            {"mergeCells": {"range": _rng(d, 0, 1, 0, 6), "mergeType": "MERGE_ALL"}},
            _fmt(d, 0, 1, 0, 6, {"backgroundColor": _rgb(INK), "textFormat": _text(20, True, MINT)}, "userEnteredFormat(backgroundColor,textFormat)"),
            {"updateDimensionProperties": {"range": {"sheetId": d, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                                           "properties": {"pixelSize": 56}, "fields": "pixelSize"}},
            {"mergeCells": {"range": _rng(d, 1, 2, 0, 6), "mergeType": "MERGE_ALL"}},
            _fmt(d, 1, 2, 0, 6, {"textFormat": _text(9, False, DIM)}, "userEnteredFormat.textFormat"),
            # KPI cards: label row + big number row
            _fmt(d, 3, 4, 0, 6, {"backgroundColor": _rgb(INK), "textFormat": _text(9, True, MINT), "horizontalAlignment": "CENTER"},
                 "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"),
            _fmt(d, 4, 5, 0, 6, {"backgroundColor": _rgb(WHITE), "textFormat": _text(24, True, INK), "horizontalAlignment": "CENTER",
                                 "numberFormat": {"type": "NUMBER", "pattern": "#,##0.#"},
                                 "borders": {"bottom": {"style": "SOLID_THICK", "colorStyle": {"rgbColor": _rgb(PINK)}}}},
                 "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,numberFormat,borders)"),
            {"updateDimensionProperties": {"range": {"sheetId": d, "dimension": "ROWS", "startIndex": 4, "endIndex": 5},
                                           "properties": {"pixelSize": 64}, "fields": "pixelSize"}},
            {"mergeCells": {"range": _rng(d, 6, 7, 0, 6), "mergeType": "MERGE_ALL"}},
            _fmt(d, 6, 7, 0, 6, {"backgroundColor": _rgb("#FFE3EC"), "textFormat": _text(11, True, INK), "wrapStrategy": "WRAP"},
                 "userEnteredFormat(backgroundColor,textFormat,wrapStrategy)"),
            {"updateDimensionProperties": {"range": {"sheetId": d, "dimension": "ROWS", "startIndex": 6, "endIndex": 7},
                                           "properties": {"pixelSize": 44}, "fields": "pixelSize"}},
        ]
        for r0, r1 in ((8, 12), (13, 20)):  # small tables: content this month, activity
            req += [
                _fmt(d, r0, r0 + 1, 0, 5, {"backgroundColor": _rgb(INK), "textFormat": _text(10, True, MINT)},
                     "userEnteredFormat(backgroundColor,textFormat)"),
                _fmt(d, r0 + 1, r1, 0, 5, {"backgroundColor": _rgb(WHITE),
                                           "borders": {"bottom": {"style": "SOLID", "colorStyle": {"rgbColor": _rgb("#E6E1D6")}}}},
                     "userEnteredFormat(backgroundColor,borders)"),
                _fmt(d, r0 + 1, r1, 1, 5, {"horizontalAlignment": "CENTER"}, "userEnteredFormat.horizontalAlignment"),
            ]
        # charts on the dashboard
        req.append(_chart(d, {"title": "Content this month", "titleTextFormat": _text(12, True),
                              "fontName": FONT, "basicChart": {
                                  "chartType": "COLUMN", "stackedType": "STACKED", "legendPosition": "BOTTOM_LEGEND",
                                  "domains": [{"domain": {"sourceRange": {"sources": [_rng(d, 8, 12, 0, 1)]}}}],
                                  "series": [{"series": {"sourceRange": {"sources": [_rng(d, 8, 12, c, c + 1)]}}, "targetAxis": "LEFT_AXIS",
                                              "colorStyle": {"rgbColor": _rgb(col)}}
                                             for c, col in ((1, "#C9C3B5"), (2, "#7FB2FF"), (3, MINT))],
                                  "headerCount": 1}}, d, 21, 0, 560, 300))
        if "Followers" in ids:
            f = ids["Followers"]
            req.append(_chart(f, {"title": "Followers vs the 1,000 goal", "titleTextFormat": _text(12, True), "fontName": FONT,
                                  "basicChart": {"chartType": "LINE", "legendPosition": "BOTTOM_LEGEND", "headerCount": 1,
                                                 "domains": [{"domain": {"sourceRange": {"sources": [_rng(f, 0, 1000, 0, 1)]}}}],
                                                 "series": [_series(f, 1, color=PINK), _series(f, 2, color=INK)]}},
                              d, 2, 7, 620, 330))
        if "Reels" in ids:
            r = ids["Reels"]
            req.append(_chart(r, {"title": "Views per reel (Instagram vs YouTube)", "titleTextFormat": _text(12, True), "fontName": FONT,
                                  "basicChart": {"chartType": "BAR", "legendPosition": "BOTTOM_LEGEND", "headerCount": 1,
                                                 "domains": [{"domain": {"sourceRange": {"sources": [_rng(r, 0, 60, 3, 4)]}}}],
                                                 "series": [_series(r, 11, 60, PINK, "BOTTOM_AXIS"), _series(r, 17, 60, INK, "BOTTOM_AXIS")]}},
                              d, 21, 7, 620, 420))
    return req


def apply_design(sid: str) -> int:
    meta = _req("GET", f"{API}/{sid}", params={"fields": "sheets(properties(sheetId,title),charts(chartId),"
                                                         "bandedRanges(bandedRangeId),conditionalFormats)"})
    req = design_requests(meta)
    _req("POST", f"{API}/{sid}:batchUpdate", json={"requests": req})
    return len(req)


def sync() -> dict:
    """Rewrite every tab from the database. Returns {tab: row_count}. No-op without the secrets."""
    if not enabled():
        return {}
    sid = env("SHEET_ID")
    meta = _req("GET", f"{API}/{sid}", params={"fields": "sheets.properties(sheetId,title)"})
    existing = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}
    data, counts = [], {}
    with dbmod.connect() as conn:
        from .drive import ensure_tables as _drive_tables

        _drive_tables(conn)
        tabs = {"Dashboard": dashboard_rows(conn)}
        for tab, sql in TABS.items():
            try:
                tabs[tab] = _rows(conn, sql)
            except Exception as e:  # table not created yet
                log.info("Sheet tab %s skipped: %s", tab, e)
    try:  # one or more tabs per team agent (Money, Offdefault leads, Products, Health ...)
        from .. import team

        for tab, rows in team.sheet_tabs().items():
            tabs.setdefault(tab, rows)
    except Exception as e:  # noqa: BLE001
        log.warning("Team sheet tabs failed: %s", e)
    missing = [t for t in tabs if t not in existing]
    if missing:
        added = _req("POST", f"{API}/{sid}:batchUpdate",
                     json={"requests": [{"addSheet": {"properties": {"title": t}}} for t in missing]})
        for rep in added.get("replies", []):
            props = rep.get("addSheet", {}).get("properties", {})
            if props:
                existing[props["title"]] = props["sheetId"]
    # Dashboard first, tabs in a fixed order, Google's empty default tab removed
    order = [{"updateSheetProperties": {"properties": {"sheetId": existing[t], "index": i}, "fields": "index"}}
             for i, t in enumerate(tabs) if t in existing]
    order += [{"deleteSheet": {"sheetId": sid_}} for t, sid_ in existing.items() if t in ("Sheet1", "Sheet 1") and t not in tabs]
    if order:
        try:
            _req("POST", f"{API}/{sid}:batchUpdate", json={"requests": order})
        except Exception as e:  # cosmetic only
            log.info("Tab ordering skipped: %s", e)
    _req("POST", f"{API}/{sid}/values:batchClear", json={"ranges": [f"'{t}'" for t in tabs]})
    for tab, rows in tabs.items():
        data.append({"range": f"'{tab}'!A1", "values": rows})
        counts[tab] = max(0, len(rows) - 1)
    _req("POST", f"{API}/{sid}/values:batchUpdate", json={"valueInputOption": "RAW", "data": data})
    with dbmod.connect() as conn:
        done = dbmod.kv_get(conn, "sheet_design_version")
    with dbmod.connect() as conn:
        has_views = _count(conn, "SELECT COUNT(*) FROM reels WHERE json_extract(insights_json,'$.views') > 0") > 0
        views_done = dbmod.kv_get(conn, "sheet_design_views") == "1"
    if has_views and not views_done:  # Google drops chart series that are empty: rebuild once views exist
        done = None
    if missing or done != DESIGN_VERSION:
        try:
            apply_design(sid)
            with dbmod.connect() as conn:
                dbmod.kv_set(conn, "sheet_design_version", DESIGN_VERSION)
                if has_views:
                    dbmod.kv_set(conn, "sheet_design_views", "1")
        except Exception as e:  # noqa: BLE001 (looks are never worth failing a run)
            log.warning("Sheet design failed: %s", e)
    return counts


def url() -> str | None:
    sid = env("SHEET_ID", required=False)
    return f"https://docs.google.com/spreadsheets/d/{sid}" if sid else None
