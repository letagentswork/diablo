"""AI Trading Lab: NSE swing trading with FAKE money (paper trading). Research only, never advice, never a real order.

Written rules, no model picks trades (Nifty 50 stocks, daily bars from Yahoo's free chart API):
  enter  - close above the 200-day average AND above the highest close of the 20 days before -> buy at the NEXT
           day's open (never at the signal's own close: that would be look-ahead)
  size   - risk 1% of the account between entry and stop; at most 20% of the account in one stock; 5 at a time
  exit   - stop 3 ATR below entry, target 6 ATR above, or after 40 trading days at the close.
  (that is DEFAULT_RULE; `research()` may switch the paper rule once a quarter, see there)
           A day that touches both stop and target counts as the stop (the honest assumption).
Costs: Indian delivery charges + slippage on every fill (constants below; verify on your broker's calculator).
Results are before income tax. Every closed daily bar since the last run is replayed in order, so missed or
paused runs catch up; a bar of today is only used after 16:00 IST (before that Yahoo shows a half-day candle).
State: kv `paper:state` (cash + positions + equity curve together, so a merge never mixes two runs' halves; the
engine is deterministic, so two runs on the same day write the same thing), one row per closed trade
`paper:trade:<sym>:<entry day>`, the last backtest in `paper:backtest`. Bars are re-fetched, never stored.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date, datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import db, fmt, telegram

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

# Nifty 50 (late 2026). NSE reviews it twice a year (Mar/Sep): update this list then.
SYMBOLS = ("ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK", "BAJAJ-AUTO", "BAJFINANCE", "BAJAJFINSV",
           "BEL", "BHARTIARTL", "CIPLA", "COALINDIA", "DRREDDY", "EICHERMOT", "ETERNAL", "GRASIM", "HCLTECH",
           "HDFCBANK", "HDFCLIFE", "HINDALCO", "HINDUNILVR", "ICICIBANK", "INDIGO", "INFY", "ITC", "JIOFIN",
           "JSWSTEEL", "KOTAKBANK", "LT", "M&M", "MARUTI", "MAXHEALTH", "NESTLEIND", "NTPC", "ONGC", "POWERGRID",
           "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN", "SUNPHARMA", "TATACONSUM", "TMPV", "TATASTEEL", "TCS",
           "TECHM", "TITAN", "TRENT", "ULTRACEMCO", "WIPRO")
INDEX = "^NSEI"  # Nifty 50 price index (no dividends; our results are price-only too)

CAPITAL = 100_000.0
RISK, MAX_POS, MAX_WEIGHT = 0.01, 5, 0.20
TREND, ATR_N, LOOKBACKS = 200, 14, (20, 55)
WARMUP = TREND + max(LOOKBACKS)


def rule_id(r: dict) -> str:
    return f"b{r['breakout']}-s{r['stop']:g}-t{r['target']:g}-h{r['hold']}{'-mkt' if r['regime'] else ''}"


# The starting rule (picked on 2021-24 only). Research may replace it once a quarter; open trades keep their own.
DEFAULT_RULE = {"breakout": 20, "stop": 3.0, "target": 6.0, "hold": 40, "regime": False}
# Research tries only this fixed list (32 rules) - never an open-ended search.
CANDIDATES = [{"breakout": b, "stop": st, "target": st * m, "hold": h, "regime": g}
              for b in LOOKBACKS for st in (2.0, 3.0) for m in (2, 3) for h in (20, 40) for g in (False, True)]
MARGIN = 0.02  # later years must beat Nifty by 2+ points, not by a hair

# Delivery charges, approximate (Dec 2026). Verify on your broker's brokerage calculator before trusting results.
BROKERAGE = 0.0        # rupees per order; many brokers charge 0 for delivery
STT = 0.001            # securities transaction tax, buy and sell
STAMP = 0.00015        # stamp duty, buy only
EXCHANGE = 0.0000297   # NSE transaction charge, both sides
SEBI_FEE = 0.000001    # SEBI turnover fee, both sides
GST = 0.18             # on brokerage + exchange + SEBI fee
DP_CHARGE = 15.93      # depository charge per stock sold
SLIP = 0.0005          # assumed slippage per fill

GATE = {"bt_trades": 30, "max_dd": 0.15, "paper_days": 63}  # 63 trading days = about 3 months
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
NOTE = "Fake money, written rules, research only: not investment advice."


def costs(value: float, side: str) -> float:
    """Charges on one fill of `value` rupees."""
    c = BROKERAGE + value * (STT + EXCHANGE + SEBI_FEE)
    c += (BROKERAGE + value * (EXCHANGE + SEBI_FEE)) * GST
    return c + (value * STAMP if side == "buy" else DP_CHARGE)


# ---------- data ----------

def fetch(sym: str, rng: str = "2y") -> dict:
    """Daily bars (split-adjusted by Yahoo) + split events {date: ratio}."""
    import requests

    ticker = sym if sym.startswith("^") else sym + ".NS"
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe='.-')}", headers=UA,
                     params={"range": rng, "interval": "1d", "events": "split"}, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    bars = []
    for i, t in enumerate(res.get("timestamp") or []):
        o, h, lo, c = (q[k][i] for k in ("open", "high", "low", "close"))
        if None in (o, h, lo, c) or c <= 0:
            continue
        b = {"d": datetime.fromtimestamp(t, IST).date().isoformat(), "o": o, "h": h, "l": lo, "c": c}
        if bars and bars[-1]["d"] == b["d"]:
            bars[-1] = b
        else:
            bars.append(b)
    splits = {datetime.fromtimestamp(int(s["date"]), IST).date().isoformat(): s["numerator"] / s["denominator"]
              for s in ((res.get("events") or {}).get("splits") or {}).values() if s.get("denominator")}
    return prep(bars, splits)


def fetch_all(rng: str = "2y") -> dict:
    from concurrent.futures import ThreadPoolExecutor

    def one(sym):
        try:
            return sym, fetch(sym, rng)
        except Exception as e:  # noqa: BLE001
            log.info("Paper lab: no data for one symbol (%s)", type(e).__name__)
            return sym, None

    with ThreadPoolExecutor(6) as pool:
        got = dict(pool.map(one, (INDEX,) + SYMBOLS))
    data = {k: v for k, v in got.items() if v and v["bars"]}
    log.info("Paper lab: data for %d of %d symbols", len(data) - (INDEX in data), len(SYMBOLS))
    return data


def prep(bars: list[dict], splits: dict | None = None) -> dict:
    """Bars + the indicators the rules need, computed once."""
    n = len(bars)
    c = [b["c"] for b in bars]
    sma, atr = [None] * n, [None] * n
    hi = {k: [None] * n for k in LOOKBACKS}
    tr = [bars[0]["h"] - bars[0]["l"] if n else 0.0] + [
        max(bars[i]["h"] - bars[i]["l"], abs(bars[i]["h"] - c[i - 1]), abs(bars[i]["l"] - c[i - 1])) for i in range(1, n)]
    s = 0.0
    for i in range(n):
        s += c[i]
        if i >= TREND:
            s -= c[i - TREND]
        if i >= TREND - 1:
            sma[i] = s / TREND
        for k in LOOKBACKS:
            if i >= k:
                hi[k][i] = max(c[i - k:i])
        if i >= ATR_N:
            atr[i] = sum(tr[i - ATR_N + 1:i + 1]) / ATR_N
    return {"bars": bars, "idx": {b["d"]: i for i, b in enumerate(bars)}, "sma": sma, "hi": hi, "atr": atr,
            "splits": splits or {}}


def market_ok(data: dict, day: str) -> bool:
    """Nifty above its own 200-day average on that day (the signal day, never a later one)."""
    P = data.get(INDEX)
    i = P["idx"].get(day) if P else None
    return i is not None and bool(P["sma"][i]) and P["bars"][i]["c"] > P["sma"][i]


def signal(P: dict, i: int, rule: dict | None = None) -> float | None:
    """Strength of a buy signal on bar i's close (None = no signal)."""
    rule = rule or DEFAULT_RULE
    c, sma, hi, atr = P["bars"][i]["c"], P["sma"][i], P["hi"][rule["breakout"]][i], P["atr"][i]
    if sma and hi and atr and c > sma and c > hi:
        return c / sma
    return None


# ---------- the engine ----------

def new_state(day: str, rule: dict | None = None) -> dict:
    rule = dict(rule or DEFAULT_RULE)
    return {"start": day, "last_day": day, "cash": CAPITAL, "pos": {}, "pending": [], "equity": [],
            "rule": rule, "rule_id": rule_id(rule), "rule_start": day}


def rule_of(st: dict) -> dict:
    return st.get("rule") or DEFAULT_RULE


def equity(st: dict) -> float:
    return st["cash"] + sum(p["qty"] * p["last"] for p in st["pos"].values())


def step(st: dict, data: dict, day: str) -> tuple[list[dict], list[dict]]:
    """Replay one trading day. Returns (buys, closed trades)."""
    buys, closed = [], []
    for sym, p in st["pos"].items():  # a split since we bought: the fetched prices are on the new basis
        for sd, ratio in (data.get(sym) or {}).get("splits", {}).items():
            if sd not in p["basis"]:
                p["basis"].append(sd)
                p["qty"] = round(p["qty"] * ratio)
                for k in ("entry", "stop", "target", "last"):
                    p[k] /= ratio
    eq, rule = equity(st), rule_of(st)
    for o in st["pending"]:  # yesterday's signals fill at today's open
        sym, P = o["sym"], data.get(o["sym"])
        i = P["idx"].get(day) if P else None
        if i is None or sym in st["pos"] or len(st["pos"]) >= MAX_POS:
            continue
        px = P["bars"][i]["o"] * (1 + SLIP)
        stop, target = px - rule["stop"] * o["atr"], px + rule["target"] * o["atr"]
        qty = int(min(eq * RISK / (px - stop), eq * MAX_WEIGHT / px, st["cash"] / (px * 1.002)))
        if qty < 1:
            continue
        fee = costs(qty * px, "buy")
        st["cash"] -= qty * px + fee
        st["pos"][sym] = {"qty": qty, "entry": px, "stop": stop, "target": target, "entry_day": day, "days": 0,
                          "fees": fee, "risk": (px - stop) * qty, "last": px, "basis": sorted(P["splits"]),
                          "hold": rule["hold"], "rule": rule_id(rule)}
        buys.append({"sym": sym, **st["pos"][sym]})
    st["pending"] = []
    for sym, p in list(st["pos"].items()):
        P = data.get(sym)
        i = P["idx"].get(day) if P else None
        if i is None:
            continue
        b = P["bars"][i]
        p["days"] += 1
        if b["l"] <= p["stop"]:  # stop first if a day touches both
            px, why = min(b["o"], p["stop"]), "stop"
        elif b["h"] >= p["target"]:
            px, why = max(b["o"], p["target"]), "target"
        elif p["days"] >= p.get("hold", DEFAULT_RULE["hold"]):  # each trade keeps the rule it was opened with
            px, why = b["c"], "time"
        else:
            p["last"] = b["c"]
            continue
        gap = why == "stop" and b["o"] < p["stop"]
        px *= 1 - SLIP
        fee = costs(p["qty"] * px, "sell")
        st["cash"] += p["qty"] * px - fee
        pnl = p["qty"] * (px - p["entry"]) - p["fees"] - fee
        closed.append({"sym": sym, "entry_day": p["entry_day"], "exit_day": day, "entry": round(p["entry"], 2),
                       "exit": round(px, 2), "qty": p["qty"], "pnl": round(pnl, 2),
                       "r": round(pnl / p["risk"], 2) if p["risk"] else 0.0, "why": why, "rule": p.get("rule", ""),
                       "tag": mistake(why, gap, p["days"], pnl)})
        del st["pos"][sym]
    cands = []
    for sym, P in (data.items() if not rule["regime"] or market_ok(data, day) else ()):
        i = P["idx"].get(day)
        if sym == INDEX or sym in st["pos"] or i is None:
            continue
        s = signal(P, i, rule)
        if s:
            cands.append((s, sym, P["atr"][i]))
    cands.sort(reverse=True)
    st["pending"] = [{"sym": s, "atr": a, "day": day} for _, s, a in cands[:MAX_POS - len(st["pos"])]]
    nifty = data[INDEX]["bars"][data[INDEX]["idx"][day]]["c"] if INDEX in data and day in data[INDEX]["idx"] else None
    st["equity"].append([day, round(equity(st), 2), nifty])
    st["last_day"] = day
    return buys, closed


def mistake(why: str, gap: bool, days: int, pnl: float) -> str:
    """What went wrong on a losing trade (a report for the owner; it never picks rules)."""
    if pnl > 0:
        return ""
    if gap:
        return "gap"
    if why == "stop" and days <= 5:
        return "false breakout"
    return {"stop": "slow slide to the stop", "time": "went nowhere", "target": "charges ate it"}[why]


def closed_days(data: dict, after: str, now: datetime) -> list[str]:
    """Trading days (from the Nifty calendar) after `after` whose close is final."""
    today = now.date().isoformat()
    done = now.hour >= 16
    return [b["d"] for b in data[INDEX]["bars"] if b["d"] > after and (b["d"] < today or (b["d"] == today and done))]


def expected_day(now: datetime) -> str:
    """The latest weekday whose session should be closed (holidays just mean one extra check)."""
    d = now.date() if now.hour >= 16 else now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.isoformat()


# ---------- memory ----------

def load() -> dict | None:
    with db.connect() as conn:
        raw = db.kv_get(conn, "paper:state")
    return json.loads(raw) if raw else None


def save(st: dict, trades: list[dict] = ()) -> None:
    with db.connect() as conn:
        db.kv_set(conn, "paper:state", json.dumps(st))
        for t in trades:
            db.kv_set(conn, f"paper:trade:{t['sym']}:{t['entry_day']}", json.dumps(t))


def trades() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT value FROM kv WHERE key LIKE 'paper:trade:%'").fetchall()
    return sorted((json.loads(r[0]) for r in rows), key=lambda t: t["exit_day"])


# ---------- stats + messages ----------

def stats(curve: list, closed: list[dict]) -> dict:
    """Return, Nifty over the same days, max drawdown, trades, win rate, average R."""
    if len(curve) < 2:
        return {"ret": 0.0, "nifty": 0.0, "dd": 0.0, "trades": len(closed), "win": 0.0, "avg_r": 0.0}
    peak, dd = curve[0][1], 0.0
    for _, e, _n in curve:
        peak = max(peak, e)
        dd = max(dd, 1 - e / peak)
    n0 = next((n for _, _, n in curve if n), None)
    n1 = next((n for _, _, n in reversed(curve) if n), None)
    wins = sum(t["pnl"] > 0 for t in closed)
    return {"ret": curve[-1][1] / curve[0][1] - 1, "nifty": (n1 / n0 - 1) if n0 and n1 else 0.0, "dd": dd,
            "trades": len(closed), "win": wins / len(closed) if closed else 0.0,
            "avg_r": sum(t["r"] for t in closed) / len(closed) if closed else 0.0}


def pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def gate(bt: dict | None, st: dict | None) -> list[tuple[bool, str]]:
    """The test before any real money: the later backtest years must hold up, then 3 months of paper trading."""
    later = (bt or {}).get("later") or {}
    if bt and st and bt.get("rule") and bt["rule"] != st.get("rule_id", rule_id(DEFAULT_RULE)):
        later = {}  # that backtest was of another rule
    ps, days = None, 0
    if st:  # paper days count from the day the current rule took over, never the old rule's days
        start = st.get("rule_start", st["start"])
        curve = [e for e in st["equity"] if e[0] >= start]
        mine = [t for t in trades() if t.get("rule", rule_id(DEFAULT_RULE)) == st.get("rule_id", rule_id(DEFAULT_RULE))]
        ps, days = stats(curve, mine), len(curve)
    return [
        (bool(later) and later["ret"] >= later["nifty"] + MARGIN, "backtest, later years: beat Nifty after costs"),
        (later.get("trades", 0) >= GATE["bt_trades"], f"backtest, later years: {GATE['bt_trades']}+ trades"),
        (bool(later) and later["dd"] <= GATE["max_dd"], f"backtest: worst drop under {GATE['max_dd']:.0%}"),
        (days >= GATE["paper_days"], f"3 months of paper trading on this rule ({days}/{GATE['paper_days']} days)"),
        (bool(ps) and days >= 2 and ps["ret"] >= ps["nifty"], "paper trading: ahead of Nifty since this rule began"),
    ]


def scorecard() -> str:
    st = load()
    if not st:
        return ("📈 <b>AI Trading Lab</b>\nThe paper account starts with ₹1,00,000 of fake money after the next NSE close.\n"
                f"<i>{NOTE}</i>")
    with db.connect() as conn:
        raw = db.kv_get(conn, "paper:backtest")
    bt = json.loads(raw) if raw else None
    s = stats(st["equity"], trades())
    eq = equity(st)
    lines = ["📈 <b>AI Trading Lab: paper account (fake money)</b>",
             f"Rule: {describe(rule_of(st))} (since {st.get('rule_start', st['start'])})",
             f"Since {st['start']}: ₹{eq:,.0f}, profit <b>₹{eq - CAPITAL:+,.0f}</b> ({pct(eq / CAPITAL - 1)}) vs Nifty "
             f"{pct(s['nifty'])}; closed trades ₹{sum(t['pnl'] for t in trades()):+,.0f}",
             f"Closed trades {s['trades']} · wins {s['win']:.0%} · avg {s['avg_r']:+.2f}R · worst drop {s['dd']:.1%}"]
    if st["pos"]:
        lines.append("<b>Holding</b>")
        for sym, p in st["pos"].items():
            lines.append(f"• {fmt.esc(sym)} {p['qty']} @ ₹{p['entry']:,.1f} → now ₹{p['last']:,.1f}, "
                         f"₹{p['qty'] * (p['last'] - p['entry']):+,.0f} so far "
                         f"(stop ₹{p['stop']:,.1f}, target ₹{p['target']:,.1f})")
    lessons = mistakes_text(trades())
    if lessons:
        lines.append(lessons)
    if st["pending"]:
        lines.append("Buying at the next open: " + ", ".join(fmt.esc(o["sym"]) for o in st["pending"]))
    if bt:
        lines.append(f"<b>Backtest</b> ({bt['from']} to {bt['to']}): earlier years {pct(bt['earlier']['ret'])} vs Nifty "
                     f"{pct(bt['earlier']['nifty'])}; later years {pct(bt['later']['ret'])} vs Nifty "
                     f"{pct(bt['later']['nifty'])}")
    else:
        lines.append("Backtest: not run yet (/paper backtest)")
    lines.append("<b>Before any real money</b>")
    checks = gate(bt, st)
    lines += [f"{'✅' if ok else '⬜'} {t}" for ok, t in checks]
    lines.append("All passed: a small real test could be considered, your call, placed by you."
                 if all(ok for ok, _ in checks) else "Not ready for real money yet.")
    lines.append(f"<i>{NOTE} Results before income tax.</i>")
    return "\n".join(lines)


def describe(r: dict) -> str:
    return (f"{r['breakout']}-day breakout, stop {r['stop']:g} ATR, target {r['target']:g} ATR, max {r['hold']} days"
            + (", only when Nifty is above its 200-day average" if r["regime"] else ""))


def mistakes_text(closed: list[dict], last: int = 30) -> str:
    """Mistake log: why the recent losing trades lost."""
    from collections import Counter

    lost = Counter(t.get("tag") for t in closed[-last:] if t["pnl"] <= 0 and t.get("tag"))
    if not lost:
        return ""
    total = sum(lost.values())
    top, n = lost.most_common(1)[0]
    tips = {"false breakout": "breakouts that failed within a week (the market filter in research targets these)",
            "gap": "prices opened below the stop (overnight news)",
            "slow slide to the stop": "trades that slowly faded to the stop",
            "went nowhere": "trades that went nowhere until the time limit",
            "charges ate it": "small wins eaten by charges"}
    return (f"<b>Mistake log</b> (last {min(last, len(closed))} trades): {total} losses; most common: {top} ({n}) - "
            f"{tips.get(top, top)}. " + ", ".join(f"{k} {v}" for k, v in lost.most_common()[1:]))


def _quarter(now: datetime) -> str:
    return f"{now.year}Q{(now.month - 1) // 3 + 1}"


def research(data: dict | None = None, now: datetime | None = None) -> dict:
    """Learning, without fooling ourselves: try the fixed CANDIDATES list, choose ONLY on the earlier 60% of the
    years, then grade that one winner once on the later 40% (pass/fail). A pass switches the paper rule (at most once
    a quarter; open trades keep their own rules; the 3-month paper count starts again)."""
    now = now or datetime.now(IST)
    data = data or fetch_all("6y")
    if INDEX not in data:
        return {"error": "no Nifty data"}
    runs = [(r, backtest(data=data, rule=r, save_it=False)) for r in CANDIDATES]
    runs = [(r, b) for r, b in runs if not b.get("error")]
    if not runs:
        return {"error": "not enough history"}
    fair = [(r, b) for r, b in runs if b["earlier"]["trades"] >= GATE["bt_trades"]] or runs
    best, bt = max(fair, key=lambda rb: rb[1]["earlier"]["ret"] - rb[1]["earlier"]["nifty"])
    later = bt["later"]
    passed = (later["ret"] >= later["nifty"] + MARGIN and later["trades"] >= GATE["bt_trades"]
              and later["dd"] <= GATE["max_dd"])
    st = load()
    current = st.get("rule_id", rule_id(DEFAULT_RULE)) if st else rule_id(DEFAULT_RULE)
    with db.connect() as conn:
        switched_q = db.kv_get(conn, "paper:rule_switched")
    switched = False
    if passed and st and rule_id(best) != current and switched_q != _quarter(now):
        st.update(rule=dict(best), rule_id=rule_id(best), rule_start=st["last_day"])
        save(st)
        switched = True
        with db.connect() as conn:
            db.kv_set(conn, "paper:rule_switched", _quarter(now))
    res = {"tried": len(runs), "best": rule_id(best), "best_rule": best, "bt": bt, "passed": passed,
           "switched": switched, "current": rule_id(best) if switched else current, "quarter": _quarter(now),
           "ran": now.date().isoformat()}
    with db.connect() as conn:
        db.kv_set(conn, "paper:research", json.dumps(res))
        db.kv_set(conn, "paper:backtest", json.dumps(bt))
    return res


def research_text(res: dict) -> str:
    if res.get("error"):
        return f"⚠️ Rule research couldn't run: {fmt.esc(res['error'])}. I'll try again next quarter (or /paper research)."
    bt, e, la = res["bt"], res["bt"]["earlier"], res["bt"]["later"]
    lines = [f"🔬 <b>AI Trading Lab: quarterly rule research</b> ({bt['from']} to {bt['to']})",
             f"Tried {res['tried']} rules from a fixed list. Chose using only the earlier years (to {bt['cut']}): "
             f"<b>{describe(res['best_rule'])}</b> ({pct(e['ret'])} vs Nifty {pct(e['nifty'])}).",
             f"Then graded it once on the later years it never saw: {pct(la['ret'])} vs Nifty {pct(la['nifty'])}, "
             f"{la['trades']} trades, worst drop {la['dd']:.1%} → <b>{'PASS' if res['passed'] else 'FAIL'}</b>"]
    if res["switched"]:
        lines.append("✅ The paper account now uses this rule. Open trades keep their old rules; the 3-month paper "
                     "count starts again.")
    elif res["passed"]:
        lines.append("It already is the paper rule, or the rule changed this quarter already: no switch.")
    else:
        lines.append("❌ Not good enough: the best rule from the earlier years didn't beat simply holding Nifty in the "
                     "later years. The paper rule stays as it is and real money stays off.")
    lines.append(f"<i>Today's Nifty 50 list on past years flatters results; before income tax. {NOTE}</i>")
    return "\n".join(lines)


def _dispatch(topic: str) -> bool:
    import requests

    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (tok and repo):
        return False
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/manual.yml/dispatches",
                          timeout=30, json={"ref": "main", "inputs": {"job": "paper", "topic": topic}},
                          headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
        return r.status_code == 204
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't start the paper %s job: %s", topic, e)
        return False


def _events_text(buys: list[dict], closed: list[dict], st: dict | None = None) -> str:
    lines = ["📈 <b>Paper trades (fake money)</b>"]
    for b in buys:
        lines.append(f"🟢 Bought {fmt.esc(b['sym'])} {b['qty']} @ ₹{b['entry']:,.1f} (stop ₹{b['stop']:,.1f}, "
                     f"target ₹{b['target']:,.1f}) on {b['entry_day']}")
    for t in closed:
        why = {"stop": "hit the stop", "target": "hit the target", "time": "time limit"}[t["why"]]
        lines.append(f"{'✅' if t['pnl'] > 0 else '🔻'} Sold {fmt.esc(t['sym'])} @ ₹{t['exit']:,.1f}: "
                     f"profit ₹{t['pnl']:+,.0f} after charges ({t['r']:+.1f}R, {why})")
    if closed:
        lines.append(f"Profit from these sales: <b>₹{sum(t['pnl'] for t in closed):+,.0f}</b>")
    if st:
        eq = equity(st)
        lines.append(f"Account now ₹{eq:,.0f}: <b>₹{eq - CAPITAL:+,.0f}</b> ({pct(eq / CAPITAL - 1)}) since the start; "
                     f"closed trades so far ₹{sum(t['pnl'] for t in trades()):+,.0f}")
    lines.append(f"<i>{NOTE}</i>")
    return "\n".join(lines)


# ---------- runs ----------

def tick(now: datetime | None = None) -> str | None:
    """From the 30-minute check: replay any newly closed NSE days; Saturday scorecard."""
    now = now or datetime.now(IST)
    out = None
    st = load()
    want = expected_day(now)
    with db.connect() as conn:
        checked = db.kv_get(conn, "paper:checked")
    if not (st and st["last_day"] >= want) and checked != want:
        data = fetch_all("2y")
        if INDEX not in data:
            log.warning("Paper lab: no Nifty data this run; will try again")
        else:
            with db.connect() as conn:
                db.kv_set(conn, "paper:checked", want)
            if not st:
                days = closed_days(data, "", now)
                if days:
                    st = new_state(days[-1])
                    st["equity"].append([days[-1], CAPITAL, data[INDEX]["bars"][data[INDEX]["idx"][days[-1]]]["c"]])
                    save(st)
                    telegram.send("📈 <b>AI Trading Lab is open</b>: a paper account with ₹1,00,000 of fake money "
                                  "trades Nifty 50 stocks by written rules from today. You'll get a note when it buys "
                                  f"or sells, and a scorecard every Saturday. /paper any time.\n<i>{NOTE}</i>")
                    out = "paper_open"
            else:
                buys, closed = [], []
                for d in closed_days(data, st["last_day"], now):
                    b, c = step(st, data, d)
                    buys += b
                    closed += c
                save(st, closed)
                log.info("Paper lab: %d buys, %d sells", len(buys), len(closed))
                if buys or closed:
                    telegram.send(_events_text(buys, closed, st))
                    out = "paper_trades"
    if now.month % 3 == 1 and now.day <= 7 and now.weekday() < 5 and now.hour >= 9:  # first week of a quarter
        q = f"paper:research_q:{_quarter(now)}"
        with db.connect() as conn:
            due = not db.kv_get(conn, q)
        if due and _dispatch("research"):  # the 32-rule test needs ~6 years of data: its own job, not this check
            with db.connect() as conn:
                db.kv_set(conn, q, now.date().isoformat())
            out = out or "paper_research"
    if now.weekday() == 5 and now.hour >= 10:
        week = f"paper:week:{now.isocalendar()[0]}-{now.isocalendar()[1]}"
        with db.connect() as conn:
            due = not db.kv_get(conn, week)
            if due:
                db.kv_set(conn, week, "1")
        if due and load():
            telegram.send(scorecard())
            out = out or "paper_scorecard"
    return out


def backtest(rng: str = "6y", data: dict | None = None, rule: dict | None = None, save_it: bool = True) -> dict:
    """Replay the same engine over past years; earlier 60% vs later 40% (the later part is the honest test)."""
    data = data or fetch_all(rng)
    if INDEX not in data:
        return {"error": "no Nifty data"}
    days = [b["d"] for b in data[INDEX]["bars"]][WARMUP:]
    if len(days) < 50:
        return {"error": "not enough history"}
    st = new_state(days[0], rule)
    st["equity"].append([days[0], CAPITAL, data[INDEX]["bars"][data[INDEX]["idx"][days[0]]]["c"]])
    closed = []
    for d in days[1:]:
        closed += step(st, data, d)[1]
    cut = st["equity"][int(len(st["equity"]) * 0.6)][0]
    early = [e for e in st["equity"] if e[0] <= cut]
    late = [e for e in st["equity"] if e[0] >= cut]
    res = {"from": days[0], "to": days[-1], "cut": cut, "symbols": len(data) - 1,
           "all": stats(st["equity"], closed),
           "earlier": stats(early, [t for t in closed if t["exit_day"] <= cut]),
           "later": stats(late, [t for t in closed if t["exit_day"] > cut]),
           "ran": date.today().isoformat(), "rule": rule_id(rule or DEFAULT_RULE)}
    if save_it:
        with db.connect() as conn:
            db.kv_set(conn, "paper:backtest", json.dumps(res))
    return res


def backtest_text(res: dict) -> str:
    if res.get("error"):
        return f"⚠️ Backtest couldn't run: {fmt.esc(res['error'])}. I'll try again later."

    def row(name, s):
        return (f"<b>{name}</b>: {pct(s['ret'])} vs Nifty {pct(s['nifty'])} · {s['trades']} trades · "
                f"wins {s['win']:.0%} · avg {s['avg_r']:+.2f}R · worst drop {s['dd']:.1%}")

    later = res["later"]
    verdict = ("The later years held up: next is 3 months of paper trading to confirm it live."
               if later["ret"] > later["nifty"] and later["dd"] <= GATE["max_dd"] else
               "The later years did NOT beat simply holding Nifty: this rule isn't good enough for real money. "
               "Good to know for ₹0. Paper trading continues so we can see it live, and we can test other rules.")
    return "\n".join([
        f"🧪 <b>Backtest: Nifty 50 rule {res.get('rule', '')}</b> ({res['from']} to {res['to']}, {res['symbols']} stocks, "
        f"fake ₹1,00,000, all charges included)",
        row("Whole period", res["all"]), row(f"Earlier years (to {res['cut']})", res["earlier"]),
        row("Later years (the honest test)", later), verdict,
        "<i>Caveats: today's Nifty 50 list applied to past years flatters results (stocks that fell out are missing); "
        f"prices without dividends on both sides; before income tax. {NOTE}</i>"])


def command(arg: str) -> str:
    """/paper -> scorecard; /paper backtest | research -> start that job (it needs a few minutes)."""
    a = arg.strip().lower()
    if a.startswith("back"):
        return ("🧪 Testing the rule on the last ~5 years of Nifty 50 data. About 5 minutes; I'll send the result here."
                if _dispatch("backtest") else "⚠️ I couldn't start the backtest just now. Try again in a few minutes.")
    if a.startswith("research") or a.startswith("learn"):
        return (f"🔬 Testing {len(CANDIDATES)} rules on ~5 years of data (chosen on the earlier years, graded on the "
                "later ones). About 10 minutes; I'll send the result here."
                if _dispatch("research") else "⚠️ I couldn't start the research just now. Try again in a few minutes.")
    return scorecard()


def run(topic: str = "") -> str:
    """Manual job `paper`: topic backtest | research | tick | (empty) scorecard."""
    t = (topic or "").strip().lower()
    if t.startswith("research"):
        res = research()
        telegram.send(research_text(res))
        return "research sent" if not res.get("error") else "research failed"
    if t.startswith("back"):
        st = load()
        res = backtest(rule=rule_of(st) if st else None)
        telegram.send(backtest_text(res))
        return "backtest sent" if not res.get("error") else "backtest failed"
    if t == "tick":
        return str(tick())
    telegram.send(scorecard())
    return "scorecard sent"
