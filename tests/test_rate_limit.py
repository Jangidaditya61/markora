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


def make_engine(monkeypatch, tmp_path):
    monkeypatch.setattr("app.engine.DATA_DIR", tmp_path)
    return Engine()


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
