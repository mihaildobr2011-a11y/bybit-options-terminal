"""Публичные данные Bybit (без ключей и регистрации): опционы, свечи, цена.

Если основной адрес api.bybit.com недоступен, пробуем зеркало api.bytick.com.
"""
from __future__ import annotations

import time

import requests

HOSTS = ["https://api.bybit.com", "https://api.bytick.com"]
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE"]
DAY_MS = 86_400_000

_s = requests.Session()
_s.headers["User-Agent"] = "bybit-options-terminal/1.0"
_host = {"i": 0}


class BybitError(RuntimeError):
    pass


def get(path: str, **params) -> dict:
    last = None
    for attempt in range(4):
        host = HOSTS[_host["i"] % len(HOSTS)]
        try:
            r = _s.get(host + path, params=params, timeout=20)
            r.raise_for_status()
            d = r.json()
            if d.get("retCode") == 0:
                return d["result"]
            last = d.get("retMsg")
        except (requests.RequestException, ValueError) as e:
            last = str(e)
            _host["i"] += 1                     # следующая попытка — через другой адрес
        time.sleep(0.7 * (attempt + 1))
    raise BybitError(f"Bybit не отвечает: {last}")


def parse_symbol(sym: str):
    """BTC-26DEC26-90000-C-USDT → ('BTC', '26DEC26', 90000.0, 'C')."""
    p = sym.split("-")
    if len(p) < 4:
        return None
    try:
        return p[0], p[1], float(p[2]), p[3]
    except ValueError:
        return None


def instruments(coin: str) -> list[dict]:
    r = get("/v5/market/instruments-info", category="option", baseCoin=coin, limit=1000)
    return [i for i in r["list"] if i.get("settleCoin") == "USDT" and i.get("status") == "Trading"]


def option_tickers(coin: str) -> list[dict]:
    """Все опционы монеты одной таблицей (числа уже переведены во float)."""
    out = []
    for t in get("/v5/market/tickers", category="option", baseCoin=coin)["list"]:
        if not t["symbol"].endswith("-USDT"):
            continue
        ps = parse_symbol(t["symbol"])
        if not ps:
            continue
        f = lambda k: float(t.get(k) or 0)  # noqa: E731
        out.append({"symbol": t["symbol"], "code": ps[1], "strike": ps[2], "type": ps[3],
                    "bid": f("bid1Price"), "ask": f("ask1Price"), "mark": f("markPrice"), "last": f("lastPrice"),
                    "iv": f("markIv"), "bid_iv": f("bid1Iv"), "ask_iv": f("ask1Iv"),
                    "delta": f("delta"), "gamma": f("gamma"), "vega": f("vega"), "theta": f("theta"),
                    "oi": f("openInterest"), "volume": f("volume24h"), "under": f("underlyingPrice"),
                    "index": f("indexPrice")})
    return out


def expiries(insts: list[dict]) -> list[tuple[str, int, float]]:
    """[(код, время экспирации ms, мин. объём)] по возрастанию."""
    seen = {}
    for i in insts:
        ps = parse_symbol(i["symbol"])
        if ps:
            seen[ps[1]] = (int(i["deliveryTime"]), float(i["lotSizeFilter"]["minOrderQty"]))
    return sorted(((c, d, q) for c, (d, q) in seen.items()), key=lambda x: x[1])


def daily_candles(coin: str, days: int = 1000) -> list[tuple]:
    """Дневные свечи фьючерса COINUSDT от старых к новым: (ms, open, high, low, close). Без текущей незакрытой."""
    r = get("/v5/market/kline", category="linear", symbol=f"{coin}USDT", interval="D", limit=min(days, 1000))
    rows = [(int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4])) for x in reversed(r["list"])]
    return rows[:-1]


def spot_price(coin: str) -> float:
    r = get("/v5/market/tickers", category="linear", symbol=f"{coin}USDT")
    return float(r["list"][0]["lastPrice"])
