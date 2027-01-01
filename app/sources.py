"""Each data source sits behind one function so it can be swapped (PRD risk table)."""
import time
import pandas as pd
import requests

TIMEOUT = 8


class RateLimited(requests.HTTPError):
    """Binance answered 429 (slow down) or 418 (this IP is banned for a while). Do NOT retry at once: keep away
    for `retry_after` seconds, otherwise the ban only gets longer."""

    def __init__(self, response, retry_after: float):
        super().__init__(f"HTTP {response.status_code}", response=response)
        self.status = response.status_code
        self.retry_after = retry_after


def _retry_after(r) -> float:
    try:
        v = float(r.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        v = 0.0
    return v if v > 0 else (180.0 if r.status_code == 418 else 60.0)


def _get(url: str, params=None, headers=None, retries: int = 3):
    """GET that retries with a growing delay on timeouts, connection errors and 5xx.
    429/418 are never retried here: they raise RateLimited so the caller can back off."""
    delay = 0.7
    for attempt in range(retries):
        last = attempt == retries - 1
        try:
            r = requests.get(url, params=params, headers=headers, timeout=TIMEOUT)
        except (requests.Timeout, requests.ConnectionError):
            if last:
                raise
            time.sleep(delay)
            delay *= 2
            continue
        if r.status_code in (418, 429):
            raise RateLimited(r, _retry_after(r))
        if r.status_code >= 500 and not last:
            time.sleep(delay)
            delay *= 2
            continue
        r.raise_for_status()
        return r.json()


def fetch_binance_klines(symbol: str, interval: str, limit: int = 200) -> pd.DataFrame:
    data = _get("https://fapi.binance.com/fapi/v1/klines",
                {"symbol": symbol, "interval": interval, "limit": limit})
    df = pd.DataFrame(data, columns=["open_time", "open", "high", "low", "close", "volume",
                                     "close_time", "qv", "n", "tb", "tq", "ig"])
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = df[c].astype(float)
    return df[["open_time", "open", "high", "low", "close", "volume"]]


_FRAME_COLS = ["open_time", "open", "high", "low", "close", "volume"]


def _frame(rows) -> pd.DataFrame:
    """rows: [open_time_ms, open, high, low, close, volume] in any order; returns oldest first, floats."""
    df = pd.DataFrame(rows, columns=_FRAME_COLS)
    for c in _FRAME_COLS:
        df[c] = df[c].astype(float)
    df["open_time"] = df["open_time"].astype("int64")
    return df.sort_values("open_time").reset_index(drop=True)


_BYBIT_IV = {"1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "2h": "120", "4h": "240", "1d": "D"}


def fetch_bybit_klines(symbol: str, interval: str, limit: int = 200) -> pd.DataFrame:
    """Backup feed (no key needed): Bybit USDT perpetual."""
    data = _get("https://api.bybit.com/v5/market/kline",
                {"category": "linear", "symbol": symbol, "interval": _BYBIT_IV.get(interval, "15"), "limit": limit})
    if data.get("retCode") != 0:
        raise RuntimeError("Bybit returned an error")
    return _frame([r[:6] for r in data["result"]["list"]])


_OKX_BAR = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1H", "2h": "2H", "4h": "4H", "1d": "1D"}


def fetch_okx_klines(symbol: str, interval: str, limit: int = 200) -> pd.DataFrame:
    """Second backup feed (no key needed): OKX USDT perpetual swap. Volume is taken in ETH (column 6), not contracts."""
    inst = symbol if "-" in symbol else symbol.replace("USDT", "-USDT") + "-SWAP"
    data = _get("https://www.okx.com/api/v5/market/candles",
                {"instId": inst, "bar": _OKX_BAR.get(interval, "15m"), "limit": limit})
    if data.get("code") != "0":
        raise RuntimeError("OKX returned an error")
    return _frame([[r[0], r[1], r[2], r[3], r[4], r[6]] for r in data["data"]])


def backup_symbol(symbol: str) -> str:
    """ETHUSDC (Binance) -> ETHUSDT (the pair the backup exchanges list most liquidly)."""
    return symbol[:-4] + "USDT" if symbol.endswith("USDC") else symbol


def fetch_coingecko_price(api_key: str) -> float:
    if not api_key:
        raise RuntimeError("CoinGecko demo key missing in config.json")
    data = _get("https://api.coingecko.com/api/v3/simple/price",
                {"ids": "ethereum", "vs_currencies": "usd"},
                {"x-cg-demo-api-key": api_key})
    return float(data["ethereum"]["usd"])


def fetch_cryptopanic_sentiment(token: str) -> dict:
    """Score in [-1, 1] from positive/negative votes on recent ETH posts."""
    if not token:
        raise RuntimeError("CryptoPanic token missing in config.json")
    data = _get("https://cryptopanic.com/api/v1/posts/",
                {"auth_token": token, "currencies": "ETH", "public": "true"})
    pos = neg = 0
    headlines = []
    for post in data.get("results", []):
        v = post.get("votes", {})
        pos += int(v.get("positive", 0)) + int(v.get("liked", 0))
        neg += int(v.get("negative", 0)) + int(v.get("disliked", 0)) + int(v.get("toxic", 0))
        if len(headlines) < 5:
            headlines.append({"title": post.get("title"), "url": post.get("url")})
    total = pos + neg
    return {"score": (pos - neg) / total if total else 0.0, "headlines": headlines}


def fetch_fear_greed() -> dict:
    d = _get("https://api.alternative.me/fng/")["data"][0]
    return {"value": int(d["value"]), "label": d["value_classification"]}
