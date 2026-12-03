"""AI Trading Lab (paper only): fills, stop-first, costs, catch-up, half-day bars, splits, backtest, messages."""
from datetime import date, datetime, timedelta

import pytest

from diablo import db as dbmod
from diablo import paperlab as pl


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass
    sent = []
    monkeypatch.setattr(pl.telegram, "send", lambda text, buttons=None: sent.append(str(text)))
    return sent


def days(n, start=date(2024, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def series(closes, ds, rng=1.0, **over):
    """Bars from closes: open = previous close, high/low = close +- rng; `over` = {index: {field: value}}."""
    bars = []
    for i, (d, c) in enumerate(zip(ds, closes)):
        b = {"d": d, "o": closes[i - 1] if i else c, "h": c + rng, "l": c - rng, "c": c}
        b.update(over.get(i, {}))
        bars.append(b)
    return bars


N = 260
DAYS = days(N + 20)


def market(stock_closes, splits=None, **over):
    """A flat Nifty + one stock (STK)."""
    ds = DAYS[:len(stock_closes)]
    return {pl.INDEX: pl.prep(series([20000.0] * len(ds), ds, rng=10)),
            "STK": pl.prep(series(stock_closes, ds, **over), splits or {})}


def flat_then_breakout():
    # 240 flat days (no signal: never above its own average or high), then a jump to a new 20-day high on day 240
    closes = [100.0] * 240 + [115.0] + [115.0] * 19
    return closes


def run_until(data, last):
    st = pl.new_state(DAYS[0])
    for d in DAYS[1:last + 1]:
        b, c = pl.step(st, data, d)
        yield d, st, b, c


def test_signal_fills_next_day_open_not_signal_close():
    data = market(flat_then_breakout())
    seen = {}
    for d, st, b, c in run_until(data, 241):
        if d == DAYS[240]:
            assert [o["sym"] for o in st["pending"]] == ["STK"] and not st["pos"]  # signal only, no fill yet
        if b:
            seen = b[0]
    assert seen["entry_day"] == DAYS[241]
    assert seen["entry"] == pytest.approx(115.0 * (1 + pl.SLIP))  # day 241 opens at day 240's close


def test_stop_counts_first_when_a_day_hits_both():
    closes = flat_then_breakout()
    data = market(closes)
    st = pl.new_state(DAYS[0])
    for d in DAYS[1:242]:
        pl.step(st, data, d)
    p = st["pos"]["STK"]
    i = 242  # a wild day touching both stop and target
    data["STK"]["bars"][i].update(o=115.0, h=p["target"] + 5, l=p["stop"] - 5, c=115.0)
    _, closed = pl.step(st, data, DAYS[i])
    assert closed and closed[0]["why"] == "stop" and closed[0]["pnl"] < 0


def test_costs_cut_profit():
    assert pl.costs(100_000, "buy") > 100_000 * pl.STT
    assert pl.costs(100_000, "sell") > pl.DP_CHARGE
    closes = flat_then_breakout()
    data = market(closes)
    st = pl.new_state(DAYS[0])
    for d in DAYS[1:242]:
        pl.step(st, data, d)
    p = st["pos"]["STK"]
    data["STK"]["bars"][242].update(o=115.0, h=p["target"] + 1, l=115.0, c=p["target"])
    _, closed = pl.step(st, data, DAYS[242])
    t = closed[0]
    gross = t["qty"] * (p["target"] - p["entry"])
    assert t["why"] == "target" and 0 < t["pnl"] < gross


def test_catch_up_and_same_day_rerun(monkeypatch, mem):
    closes = flat_then_breakout()
    data = market(closes)
    monkeypatch.setattr(pl, "fetch_all", lambda rng="2y": data)
    d0 = datetime.fromisoformat(DAYS[238] + "T17:00").replace(tzinfo=pl.IST)
    assert pl.tick(d0) == "paper_open" and pl.load()["last_day"] == DAYS[238]
    later = datetime.fromisoformat(DAYS[243] + "T17:00").replace(tzinfo=pl.IST)  # 5 missed days at once
    pl.tick(later)
    st = pl.load()
    assert st["last_day"] == DAYS[243] and "STK" in st["pos"] and [e[0] for e in st["equity"]][-5:] == DAYS[239:244]
    calls = []
    monkeypatch.setattr(pl, "fetch_all", lambda rng="2y": calls.append(1) or data)
    pl.tick(later + timedelta(minutes=30))  # second run the same evening: nothing to do, no download
    assert not calls and pl.load()["equity"] == st["equity"]


def test_half_day_bar_is_ignored_before_close():
    data = market(flat_then_breakout())
    morning = datetime.fromisoformat(DAYS[240] + "T11:00").replace(tzinfo=pl.IST)
    assert pl.closed_days(data, DAYS[238], morning) == [DAYS[239]]
    evening = morning.replace(hour=16, minute=5)
    assert pl.closed_days(data, DAYS[238], evening) == [DAYS[239], DAYS[240]]
    assert pl.expected_day(morning) == DAYS[239]


def test_split_is_not_a_fake_loss():
    closes = flat_then_breakout()
    data = market(closes)
    st = pl.new_state(DAYS[0])
    for d in DAYS[1:242]:
        pl.step(st, data, d)
    before = pl.equity(st)
    qty = st["pos"]["STK"]["qty"]
    # Yahoo now shows a 1:2 split: every price is halved, the split appears in events
    halved = [c / 2 for c in closes]
    data["STK"] = pl.prep(series(halved, DAYS[:len(closes)]), {DAYS[242]: 2.0})
    pl.step(st, data, DAYS[242])
    p = st["pos"]["STK"]
    assert p["qty"] == qty * 2 and pl.equity(st) == pytest.approx(before, rel=0.02)


def test_backtest_and_scorecard(monkeypatch, mem):
    import math

    ds = days(700)
    stock = [100 + 20 * math.sin(i / 25) + i * 0.08 for i in range(700)]
    data = {pl.INDEX: pl.prep(series([20000 + i for i in range(700)], ds, rng=10)),
            "STK": pl.prep(series(stock, ds, rng=1.5))}
    res = pl.backtest(data=data)
    assert res["all"]["trades"] > 0 and res["cut"] > res["from"]
    text = pl.backtest_text(res)
    assert "Later years" in text and "not investment advice" in text and "Nifty" in text
    assert "starts with ₹1,00,000" in pl.scorecard()  # no paper account yet
    st = pl.new_state(ds[-1])
    st["equity"].append([ds[-1], pl.CAPITAL, 20000.0])
    pl.save(st)
    card = pl.scorecard()
    assert "Before any real money" in card and "⬜ 3 months of paper trading" in card and "Not ready" in card


def test_saturday_scorecard_once(monkeypatch, mem):
    st = pl.new_state("2026-12-04")
    st["equity"].append(["2026-12-04", pl.CAPITAL, 26000.0])
    pl.save(st)
    sat = datetime(2026, 12, 5, 11, tzinfo=pl.IST)
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "paper:checked", pl.expected_day(sat))
    assert pl.tick(sat) == "paper_scorecard"
    assert pl.tick(sat + timedelta(hours=1)) is None and len(mem) == 1


def test_command_backtest_dispatches(monkeypatch):
    import requests

    calls = []

    class R:
        status_code = 204

    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(requests, "post", lambda url, **k: calls.append(k["json"]) or R())
    assert "5 minutes" in pl.command("backtest")
    assert calls[0]["inputs"] == {"job": "paper", "topic": "backtest"}
    assert "AI Trading Lab" in pl.command("")


def fake_bt(win_id, later_ret):
    """Backtest stand-in: rule `win_id` is best on the earlier years; its later-years return is `later_ret`."""
    def bt(rng="6y", data=None, rule=None, save_it=True):
        good = pl.rule_id(rule) == win_id
        s = lambda r: {"ret": r, "nifty": 0.05, "dd": 0.1, "trades": 40, "win": 0.5, "avg_r": 0.1}  # noqa: E731
        return {"from": "2021-01-01", "to": "2026-12-01", "cut": "2024-06-01", "symbols": 50, "rule": pl.rule_id(rule),
                "all": s(0.1), "earlier": s(0.4 if good else 0.0), "later": s(later_ret)}
    return bt


def test_research_switches_once_a_quarter_and_restarts_the_paper_count(monkeypatch, mem):
    win = pl.CANDIDATES[5]
    monkeypatch.setattr(pl, "backtest", fake_bt(pl.rule_id(win), 0.20))
    data = {pl.INDEX: {"bars": []}}
    st = pl.new_state("2026-09-01")
    st["equity"] = [[d, pl.CAPITAL, 20000.0] for d in days(70, date(2026, 9, 1))]
    st["last_day"] = st["equity"][-1][0]
    st["pos"]["OLD"] = {"qty": 1, "entry": 100, "stop": 90, "target": 120, "entry_day": "2026-11-01", "days": 3,
                        "fees": 0, "risk": 10, "last": 100, "basis": [], "hold": 40, "rule": st["rule_id"]}
    pl.save(st)
    assert "⬜ 3 months of paper trading on this rule (70/63" not in pl.scorecard()  # 70 days: that check passes
    now = datetime(2026, 10, 2, 10, tzinfo=pl.IST)
    res = pl.research(data=data, now=now)
    assert res["tried"] == len(pl.CANDIDATES) == 32 and res["passed"] and res["switched"]
    text = pl.research_text(res)
    assert "Tried 32 rules" in text and "PASS" in text and "only the earlier years" in text
    st = pl.load()
    assert st["rule_id"] == pl.rule_id(win) and st["pos"]["OLD"]["hold"] == 40  # open trade keeps its own rule
    assert "3 months of paper trading on this rule (1/63 days)" in pl.scorecard()  # count starts again
    other = pl.CANDIDATES[9]
    monkeypatch.setattr(pl, "backtest", fake_bt(pl.rule_id(other), 0.20))
    again = pl.research(data=data, now=now + timedelta(days=20))  # same quarter: no second switch
    assert again["passed"] and not again["switched"] and pl.load()["rule_id"] == pl.rule_id(win)


def test_research_fail_keeps_the_rule(monkeypatch, mem):
    monkeypatch.setattr(pl, "backtest", fake_bt(pl.rule_id(pl.CANDIDATES[3]), 0.06))  # beats Nifty by a hair only
    pl.save(pl.new_state("2026-11-01"))
    res = pl.research(data={pl.INDEX: {"bars": []}}, now=datetime(2026, 10, 2, tzinfo=pl.IST))
    assert not res["passed"] and not res["switched"] and pl.load()["rule_id"] == pl.rule_id(pl.DEFAULT_RULE)
    assert "FAIL" in pl.research_text(res)


def test_market_filter_reads_the_signal_day():
    closes = [100.0] * 240 + [115.0] * 20
    ds = DAYS[:260]
    nifty = [20000.0] * 240 + [25000.0] * 20
    nifty[240] = 19000.0  # under its 200-day average on the signal day, far above it the day after
    data = {pl.INDEX: pl.prep(series(nifty, ds, rng=10)), "STK": pl.prep(series(closes, ds))}
    assert not pl.market_ok(data, DAYS[240]) and pl.market_ok(data, DAYS[241])
    st = pl.new_state(DAYS[0], {**pl.DEFAULT_RULE, "regime": True})
    for d in DAYS[1:241]:
        pl.step(st, data, d)
    assert st["pending"] == []  # no buy: the filter looked at the signal day, not tomorrow
    plain = pl.new_state(DAYS[0])
    for d in DAYS[1:241]:
        pl.step(plain, data, d)
    assert [o["sym"] for o in plain["pending"]] == ["STK"]


def test_mistake_log_names_the_most_common_loss():
    closed = [{"pnl": -10, "tag": "false breakout"}] * 3 + [{"pnl": -5, "tag": "gap"}, {"pnl": 20, "tag": ""}]
    text = pl.mistakes_text(closed)
    assert "4 losses" in text and "most common: false breakout (3)" in text
    assert pl.mistake("stop", False, 2, -5) == "false breakout" and pl.mistake("stop", True, 2, -5) == "gap"
    assert pl.mistake("time", False, 40, -1) == "went nowhere" and pl.mistake("target", False, 3, 50) == ""
