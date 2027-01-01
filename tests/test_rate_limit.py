import time

import pytest
import requests

from app import sources
from app.engine import Engine, _Paused, explain_error


class FakeResp:
    def __init__(self, code, headers=None):
        self.status_code, self.headers = code, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)

    def json(self):
        return []


@pytest.mark.parametrize("code,header,expected", [(418, {"Retry-After": "300"}, 300), (418, {}, 180), (429, {}, 60)])
def test_418_and_429_are_not_retried(monkeypatch, code, header, expected):
    calls = []
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: calls.append(1) or FakeResp(code, header))
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    with pytest.raises(sources.RateLimited) as ei:
        sources._get("https://x.test")
    assert len(calls) == 1 and ei.value.retry_after == expected and ei.value.status == code


def test_5xx_is_still_retried(monkeypatch):
    seq = iter([FakeResp(502), FakeResp(200)])
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: next(seq))
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    assert sources._get("https://x.test") == []


def make_engine(monkeypatch, tmp_path, backup=False):
    monkeypatch.setattr("app.engine.DATA_DIR", tmp_path)
    eng = Engine()
    eng.cfg["use_backup_feeds"] = backup        # tests must never reach the real Bybit/OKX unless they mock it
    return eng


def test_engine_backs_off_after_418_and_stops_calling_binance(monkeypatch, tmp_path):
    eng = make_engine(monkeypatch, tmp_path)
    calls = []

    def boom(*a, **k):
        calls.append(1)
        r = FakeResp(418, {"Retry-After": "120"})
        raise sources.RateLimited(r, 120.0)

    monkeypatch.setattr(sources, "fetch_binance_klines", boom)
    monkeypatch.setattr(sources, "fetch_coingecko_price", lambda k: (_ for _ in ()).throw(RuntimeError("no key")))
    eng._price_cycle()
    assert len(calls) == 1 and eng._blocked_until > time.time() + 100
    for _ in range(5):                       # five more cycles while blocked: Binance must not be called again
        eng._price_cycle()
    assert len(calls) == 1
    msg = " ".join(eng.state["errors"])
    assert "blocked" in msg or "limited" in msg
    assert "http" not in msg.lower().replace("(http 418)", "") and "fapi" not in msg   # no URL on screen


def test_engine_recovers_after_the_pause(monkeypatch, tmp_path):
    eng = make_engine(monkeypatch, tmp_path)
    eng._blocked_until = time.time() - 1
    eng._backoff_n = 3
    monkeypatch.setattr(sources, "fetch_binance_klines", lambda *a, **k: (_ for _ in ()).throw(requests.Timeout()))
    monkeypatch.setattr(sources, "fetch_coingecko_price", lambda k: (_ for _ in ()).throw(RuntimeError("no key")))
    eng._price_cycle()                       # a timeout is not a ban: no new pause
    assert eng._blocked_until < time.time()


def test_next_trade_does_not_call_binance_while_paused(monkeypatch, tmp_path):
    eng = make_engine(monkeypatch, tmp_path)
    eng._blocked_until = time.time() + 90
    monkeypatch.setattr(sources, "fetch_binance_klines", lambda *a, **k: pytest.fail("called Binance during pause"))
    events = list(eng.predict_steps())
    assert events[-1]["id"] == "error" and "waiting" in events[-1]["detail"]


def test_messages():
    assert "blocked this server" in explain_error(sources.RateLimited(FakeResp(418), 120))
    assert "rate-limiting" in explain_error(sources.RateLimited(FakeResp(429), 60))
    assert "reconnect by itself" in explain_error(_Paused(120))


# ---------------- backup feeds
BYBIT = {"retCode": 0, "result": {"list": [["1798785000000", "1600.28", "1605.15", "1600.21", "1601.43", "6694.63", "1"],
                                           ["1798784100000", "1594.68", "1602.64", "1594.38", "1600.28", "9284.61", "1"]]}}
OKX = {"code": "0", "data": [["1798785000000", "1600.26", "1604.86", "1600.17", "1601.44", "289850", "28985.079", "x", "0"],
                             ["1798784100000", "1594.67", "1602.75", "1594.38", "1600.27", "322606", "32260.68", "x", "1"]]}


def test_backup_feed_parsers_give_same_shape_as_binance(monkeypatch):
    monkeypatch.setattr(sources, "_get", lambda url, params=None, **k: BYBIT if "bybit" in url else OKX)
    for df in (sources.fetch_bybit_klines("ETHUSDT", "15m"), sources.fetch_okx_klines("ETHUSDT", "15m")):
        assert list(df.columns) == ["open_time", "open", "high", "low", "close", "volume"]
        assert df["open_time"].is_monotonic_increasing and df["close"].iloc[-1] == pytest.approx(1601.4, abs=0.1)
    assert sources.fetch_okx_klines("ETHUSDT", "15m")["volume"].iloc[-1] == pytest.approx(28985.079)   # ETH, not contracts
    assert sources.backup_symbol("ETHUSDC") == "ETHUSDT" and sources.backup_symbol("BTCUSDT") == "BTCUSDT"


def test_engine_uses_backup_when_binance_bans_us_and_reports_source(monkeypatch, tmp_path):
    eng = make_engine(monkeypatch, tmp_path, backup=True)
    binance_calls = []

    def banned(*a, **k):
        binance_calls.append(1)
        raise sources.RateLimited(FakeResp(418, {"Retry-After": "120"}), 120.0)

    import numpy as np
    import pandas as pd
    n = 220
    close = 1500 + np.cumsum(np.random.default_rng(1).normal(0, 1.5, n))
    df = pd.DataFrame({"open_time": (np.arange(n) * 900_000 + 1_700_000_000_000).astype("int64"), "open": close,
                       "high": close + 1, "low": close - 1, "close": close, "volume": 100.0})
    monkeypatch.setattr(sources, "fetch_binance_klines", banned)
    monkeypatch.setattr(sources, "fetch_bybit_klines", lambda sym, iv, limit=200: df)
    eng._price_cycle()
    assert eng.state["price_source"] == "Bybit (backup)" and eng.state["price"] == pytest.approx(close[-1])
    assert eng.state["indicators"] is not None and not eng.state["indicators_paused"]
    for _ in range(4):
        eng._price_cycle()
    assert len(binance_calls) == 1                          # paused: Binance is not hit again, data keeps flowing


def test_falls_through_to_okx_then_reports_binance_error(monkeypatch, tmp_path):
    eng = make_engine(monkeypatch, tmp_path, backup=True)
    monkeypatch.setattr(sources, "fetch_binance_klines", lambda *a, **k: (_ for _ in ()).throw(requests.Timeout()))
    monkeypatch.setattr(sources, "fetch_bybit_klines", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError()))
    monkeypatch.setattr(sources, "fetch_okx_klines", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError()))
    with pytest.raises(requests.Timeout):
        eng._load_candles()
