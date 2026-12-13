import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import strategy as stg  # noqa: E402
from bybit import parse_symbol  # noqa: E402
from pricing import greeks, implied_vol, price  # noqa: E402

DAY = stg.DAY_MS


def row(k, t, bid, ask, delta, iv=0.6, code="1JAN27"):
    return {"symbol": f"X-{code}-{k:g}-{t}-USDT", "code": code, "strike": float(k), "type": t, "bid": bid,
            "ask": ask, "mark": (bid + ask) / 2, "iv": iv, "delta": delta}


CHAIN = [row(100, "C", 4.8, 5, 0.5), row(100, "P", 4.8, 5, -0.5), row(110, "C", 1.9, 2, 0.26),
         row(90, "P", 1.9, 2, -0.24), row(120, "C", 0.4, 0.5, 0.08), row(80, "P", 0.4, 0.5, -0.08)]


def test_parse_symbol():
    assert parse_symbol("BTC-26DEC26-90000-C-USDT") == ("BTC", "26DEC26", 90000.0, "C")
    assert parse_symbol("bad") is None


def test_black_scholes_parity_and_greeks():
    S, K, t, iv = 100, 105, 30 / 365, 0.7
    c, p = price(S, K, t, iv, "C"), price(S, K, t, iv, "P")
    assert abs((c - p) - (S - K)) < 1e-9                       # паритет колл-пут при ставке 0
    g = greeks(S, K, t, iv, "C")
    h = 0.01
    assert abs(g["delta"] - (price(S + h, K, t, iv, "C") - price(S - h, K, t, iv, "C")) / (2 * h)) < 1e-4
    assert abs(g["vega"] - (price(S, K, t, iv + 0.01, "C") - c)) < 0.01
    assert abs(implied_vol(c, S, K, t, "C") - iv) < 1e-6
    assert price(120, 100, 0, 0.5, "C") == 20 and price(120, 100, 0, 0.5, "P") == 0


def test_long_straddle_shape():
    now = 0
    legs = stg.preset("long_straddle", CHAIN, 101, 10 * DAY, 1.0)
    assert [lg["strike"] for lg in legs] == [100, 100] and all(lg["side"] == 1 for lg in legs)
    paid = stg.cost(legs)
    assert 10 < paid < 10.1                                     # 5 + 5 + комиссия
    grid = np.linspace(70, 130, 601)
    sim, exp = stg.curves(legs, grid, now)
    assert abs(exp.min() + paid) < 1e-9                        # худший случай — потерять премию
    bes = stg.breakevens(grid, exp)
    assert len(bes) == 2 and abs(bes[0] - (100 - paid)) < 0.1 and abs(bes[1] - (100 + paid)) < 0.1
    lo, hi = stg.max_loss_profit(legs, grid)
    assert abs(lo + paid) < 1e-9 and hi is None                # прибыль не ограничена
    assert (sim >= exp - 1e-9).all()                           # до экспирации у купленных опционов есть время
    g = stg.total_greeks(legs, 100, now)
    assert abs(g["delta"]) < 0.1 and g["gamma"] > 0 and g["vega"] > 0 and g["theta"] < 0


def test_strangle_and_short():
    legs = stg.preset("long_strangle", CHAIN, 100, 10 * DAY, 1.0)
    assert sorted(lg["strike"] for lg in legs) == [90, 110]
    short = stg.preset("short_straddle", CHAIN, 100, 10 * DAY, 1.0)
    assert all(lg["side"] == -1 and lg["entry"] == 4.8 for lg in short)   # продаём по bid
    assert stg.cost(short) < 0                                            # получили премию
    lo, hi = stg.max_loss_profit(short, np.linspace(50, 150, 101))
    assert hi is not None and hi > 9


def test_heatmap_time_decay():
    legs = stg.preset("long_straddle", CHAIN, 100, 10 * DAY, 1.0)
    days, z = stg.heatmap(legs, np.array([100.0]), 0, steps=5)
    assert days[0] == 0 and abs(days[-1] - 10) < 1e-9
    assert all(z[i, 0] >= z[i + 1, 0] for i in range(len(days) - 1))   # цена стоит — стрэддл тает


def test_vol_state_and_history():
    rng = np.random.default_rng(3)
    r = np.concatenate([rng.normal(0, 0.04, 400), rng.normal(0, 0.004, 15)])
    closes = 100 * np.exp(np.cumsum(r))
    candles = [(i * DAY, c, c * 1.02, c * 0.98, c) for i, c in enumerate(closes)]
    rv, z = stg.vol_state(candles)
    assert z[-1] < -1.5 and np.isnan(z[:150]).all()
    legs = stg.preset("long_straddle", CHAIN, 100, 10 * DAY, 1.0)
    t = stg.history_test(candles, legs, 100, 0, z, float(z[-1]))
    a = t["all"]
    assert t["days"] == 10 and a["n"] == len(candles) - 10
    assert 0 <= a["win"] <= a["touch"] <= 1
    assert a["ev_pct"] is not None
