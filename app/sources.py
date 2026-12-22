"""Each data source sits behind one function so it can be swapped (PRD risk table)."""
import time
import pandas as pd
import requests

TIMEOUT = 8


def _get(url: str, params=None, headers=None, retries: int = 3):
    """GET that retries with a growing delay on timeouts, connection errors, HTTP 429 and 5xx."""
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
        if (r.status_code == 429 or r.status_code >= 500) and not last:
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
