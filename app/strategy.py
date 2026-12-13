"""Позиция из нескольких опционов («ног»): прибыль/убыток, греки, безубыток, готовые стратегии,
а также анализ волатильности (Z-score) и проверка стратегии на истории.

Нога — словарь:
  symbol, code, expiry (ms), strike, type ('C'/'P'), side (+1 купить / −1 продать), qty (монет),
  entry (цена входа за 1 монету), iv (волатильность в долях, по ней считаем «сегодня»).
"""
from __future__ import annotations

import math

import numpy as np

from pricing import YEAR, greeks, price

DAY_MS = 86_400_000
FEE_RATE, FEE_CAP = 0.0003, 0.07      # комиссия тейкера Bybit: 0,03% от цены монеты, но не больше 7% цены опциона


def fee(opt_price, spot):
    return min(FEE_RATE * spot, FEE_CAP * opt_price)


def make_leg(row, side, qty, expiry_ms, spot):
    """Нога из строки тикера: покупка — по ask (так реально купишь по рынку), продажа — по bid."""
    entry = row["ask"] if side > 0 else row["bid"]
    if entry <= 0:
        entry = row["mark"]
    return {"symbol": row["symbol"], "code": row["code"], "expiry": int(expiry_ms), "strike": float(row["strike"]),
            "type": row["type"], "side": int(side), "qty": float(qty), "entry": float(entry),
            "iv": float(row["iv"]) or 0.5, "fee": fee(entry, spot)}


def leg_value(leg, S, now_ms, iv_shift=0.0):
    """Стоимость 1 монеты опциона в момент now_ms при цене S (после экспирации — внутренняя стоимость)."""
    t = max(0.0, (leg["expiry"] - now_ms) / DAY_MS / YEAR)
    return price(S, leg["strike"], t, max(0.01, leg["iv"] + iv_shift), leg["type"])


def pnl(legs, S, now_ms, iv_shift=0.0):
    """Прибыль/убыток всей позиции в $ (с комиссией за вход)."""
    total = 0.0
    for lg in legs:
        total += lg["side"] * lg["qty"] * (leg_value(lg, S, now_ms, iv_shift) - lg["entry"]) - lg["qty"] * lg["fee"]
    return total


def cost(legs):
    """Сколько платишь при входе ($): плюс — заплатил, минус — получил премию."""
    return sum(lg["side"] * lg["qty"] * lg["entry"] + lg["qty"] * lg["fee"] for lg in legs)


def first_expiry(legs):
    return min(lg["expiry"] for lg in legs)


def curves(legs, grid, now_ms, days_ahead=0.0, iv_shift=0.0):
    """Две линии, как в терминале: «симуляция» (через N дней, со сдвигом IV) и «на экспирации»."""
    t_sim = min(now_ms + days_ahead * DAY_MS, first_expiry(legs))
    sim = np.array([pnl(legs, s, t_sim, iv_shift) for s in grid])
    exp = np.array([pnl(legs, s, first_expiry(legs)) for s in grid])
    return sim, exp


def breakevens(grid, values):
    """Цены, где линия прибыли пересекает ноль (линейная интерполяция)."""
    out = []
    for i in range(len(grid) - 1):
        a, b = values[i], values[i + 1]
        if a == 0:
            out.append(float(grid[i]))
        elif a * b < 0:
            out.append(float(grid[i] + (grid[i + 1] - grid[i]) * (-a) / (b - a)))
    return out


def total_greeks(legs, S, now_ms, iv_shift=0.0):
    g = {"delta": 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
    for lg in legs:
        t = max(0.0, (lg["expiry"] - now_ms) / DAY_MS / YEAR)
        one = greeks(S, lg["strike"], t, max(0.01, lg["iv"] + iv_shift), lg["type"])
        for k in g:
            g[k] += lg["side"] * lg["qty"] * one[k]
    return g


def max_loss_profit(legs, grid):
    """Максимальный убыток/прибыль на экспирации по сетке; прибыль может быть «без ограничения»."""
    pts = sorted(set(np.asarray(grid, float).tolist()) | {lg["strike"] for lg in legs})   # экстремумы — на страйках
    exp = np.array([pnl(legs, s, first_expiry(legs)) for s in pts])
    calls = sum(lg["side"] * lg["qty"] for lg in legs if lg["type"] == "C")
    unlimited = calls > 0
    return float(exp.min()), (None if unlimited else float(exp.max()))


def heatmap(legs, grid, now_ms, steps=8, iv_shift=0.0):
    """Таблица прибыли: строки — дни до экспирации, столбцы — цена."""
    end = first_expiry(legs)
    days = np.linspace(0, max(0.0, (end - now_ms) / DAY_MS), steps)
    z = np.array([[pnl(legs, s, now_ms + d * DAY_MS, iv_shift) for s in grid] for d in days])
    return days, z


# ---------------------------------------------------------------- готовые стратегии
def preset(name, chain, spot, expiry_ms, qty, delta_target=0.25):
    """Стрэддл: купить колл и пут на страйке у цены. Стрэнгл: купить колл и пут ~25 дельты (дальше от цены).
    Короткие версии — то же самое, но продать (зарабатываешь, если цена стоит на месте)."""
    calls = {r["strike"]: r for r in chain if r["type"] == "C" and r["ask"] > 0}
    puts = {r["strike"]: r for r in chain if r["type"] == "P" and r["ask"] > 0}
    both = sorted(set(calls) & set(puts))
    if not both:
        return []
    side = -1 if name.startswith("short") else 1
    if name.endswith("straddle"):
        k = min(both, key=lambda s: abs(s - spot))
        kc = kp = k
    else:
        oc = [s for s in calls if s > spot and calls[s]["delta"] > 0]
        op = [s for s in puts if s < spot and puts[s]["delta"] < 0]
        if not oc or not op:
            return []
        kc = min(oc, key=lambda s: abs(calls[s]["delta"] - delta_target))
        kp = min(op, key=lambda s: abs(-puts[s]["delta"] - delta_target))
    return [make_leg(calls[kc], side, qty, expiry_ms, spot), make_leg(puts[kp], side, qty, expiry_ms, spot)]


# ---------------------------------------------------------------- волатильность
def rv_series(closes, win=7):
    """Скользящая реализованная волатильность (годовая, в долях) по дневным свечам."""
    r = np.diff(np.log(np.asarray(closes, float)))
    if len(r) < win:
        return np.array([])
    w = np.lib.stride_tricks.sliding_window_view(r, win)
    return w.std(axis=1, ddof=1) * math.sqrt(365)


def zscores(series, look=180):
    """Z-score: насколько текущее значение необычно по сравнению с прошлыми look днями (без заглядывания вперёд)."""
    s = np.asarray(series, float)
    z = np.full(len(s), np.nan)
    for i in range(look, len(s)):
        h = s[i - look:i]
        sd = h.std()
        if sd > 0:
            z[i] = (s[i] - h.mean()) / sd
    return z


def vol_state(candles, win=7, look=180):
    """RV и Z-score по каждой свече (NaN, где не хватает истории)."""
    closes = [c[4] for c in candles]
    rv = rv_series(closes, win)
    z = zscores(rv, look)
    rv_c = np.full(len(closes), np.nan)
    z_c = np.full(len(closes), np.nan)
    rv_c[win:] = rv
    z_c[win:] = z
    return rv_c, z_c


def z_word(z):
    if z is None or math.isnan(z):
        return "нет данных"
    if z <= -1.5:
        return "🧊 сильное затишье"
    if z <= -1:
        return "🟡 затишье"
    if z < 1:
        return "⚪ обычный рынок"
    return "🔥 рынок уже бурный"


def history_test(candles, legs, spot, now_ms, z_c=None, z_now=None, band=0.5):
    """Что было бы в прошлом с той же позицией, перенесённой на прошлые даты (в % от тогдашней цены).
    Держим до первой экспирации, считаем по ценам закрытия. Возвращает доли окон:
      win — итог в плюсе, touch — хотя бы раз в пути была прибыль (если закрыть вовремя), ev — средний итог в $,
      ev_pct — средний итог в % от вложенного (для покупки опционов)."""
    if not legs:
        return None
    T = max(1, int(math.ceil((first_expiry(legs) - now_ms) / DAY_MS)))   # держим до первой экспирации
    c = np.array([k[4] for k in candles], float)
    hi = np.array([k[2] for k in candles], float)
    lo = np.array([k[3] for k in candles], float)
    n = len(c) - T
    if n < 60:
        return None
    end_ms = first_expiry(legs)
    paid = cost(legs)
    res = []
    for i in range(n):
        path_hi, path_lo = hi[i + 1:i + T + 1].max() / c[i], lo[i + 1:i + T + 1].min() / c[i]
        final = pnl(legs, spot * c[i + T] / c[i], end_ms)
        best = max(pnl(legs, spot * path_hi, end_ms), pnl(legs, spot * path_lo, end_ms))
        res.append((i, final, best))

    def agg(rows):
        if not rows:
            return None
        f = np.array([r[1] for r in rows])
        b = np.array([r[2] for r in rows])
        out = {"n": len(rows), "win": float((f > 0).mean()), "touch": float((b > 0).mean()),
               "ev": float(f.mean()), "median": float(np.median(f))}
        out["ev_pct"] = out["ev"] / paid if paid > 0 else None
        return out

    out = {"all": agg(res), "sim": None, "days": T}
    if z_c is not None and z_now is not None and not math.isnan(z_now):
        sim = [r for r in res if not math.isnan(z_c[r[0]]) and abs(z_c[r[0]] - z_now) <= band]
        if len(sim) >= 30:
            out["sim"] = agg(sim)
    return out
