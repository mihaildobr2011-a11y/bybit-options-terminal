"""Формула Блэка–Шоулза: цена опциона и «греки». Ставка 0 — так считает и Bybit для USDT-опционов.

Единицы, как на бирже:
  delta — на сколько $ меняется цена опциона, если монета подорожает на $1;
  gamma — на сколько меняется delta на каждый $1 движения монеты;
  vega  — на сколько $ меняется цена при росте IV на 1 пункт (1%);
  theta — сколько $ опцион теряет за 1 день при прочих равных.
"""
from __future__ import annotations

import math

YEAR = 365.0


def _n(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _pdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def price(S, K, t_years, iv, kind):
    """kind — 'C' (колл) или 'P' (пут). iv в долях (0.55 = 55%)."""
    if t_years <= 0 or iv <= 0 or S <= 0:
        return max(S - K, 0.0) if kind == "C" else max(K - S, 0.0)
    sq = iv * math.sqrt(t_years)
    d1 = (math.log(S / K) + 0.5 * iv * iv * t_years) / sq
    d2 = d1 - sq
    if kind == "C":
        return S * _n(d1) - K * _n(d2)
    return K * _n(-d2) - S * _n(-d1)


def greeks(S, K, t_years, iv, kind):
    if t_years <= 0 or iv <= 0 or S <= 0:
        itm = (S > K) if kind == "C" else (S < K)
        return {"delta": (1.0 if kind == "C" else -1.0) if itm else 0.0, "gamma": 0.0, "vega": 0.0, "theta": 0.0}
    sq = iv * math.sqrt(t_years)
    d1 = (math.log(S / K) + 0.5 * iv * iv * t_years) / sq
    pdf = _pdf(d1)
    delta = _n(d1) if kind == "C" else _n(d1) - 1
    gamma = pdf / (S * sq)
    vega = S * pdf * math.sqrt(t_years) / 100
    theta = -S * pdf * iv / (2 * math.sqrt(t_years)) / YEAR
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta}


def implied_vol(target, S, K, t_years, kind, lo=0.01, hi=5.0):
    """IV по цене (бисекция). None, если цена вне разумных границ."""
    if t_years <= 0 or target <= 0:
        return None
    if not (price(S, K, t_years, lo, kind) <= target <= price(S, K, t_years, hi, kind)):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if price(S, K, t_years, mid, kind) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
