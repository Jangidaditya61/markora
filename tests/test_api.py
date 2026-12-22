import json

import pytest
import requests
from fastapi.testclient import TestClient

from app import main, sources
from app.paper import PaperTrader


@pytest.fixture
def client(tmp_path):
    main.engine.paper = PaperTrader(tmp_path, fee_pct=0.0)
    main.engine.state.update(price=100.0)
    c = TestClient(main.app)  # no lifespan: background loop is not started
    c.post("/api/login", json={"username": main.engine.cfg["auth_user"], "password": main.engine.cfg["auth_password"]})
    return c


def test_api_requires_login():
    c = TestClient(main.app)
    assert c.get("/api/state").status_code == 401
    assert c.post("/api/predict").status_code == 401
    assert c.get("/", follow_redirects=False).status_code in (302, 307)


def test_predict_refused_while_paper_trade_running(client):
    plan = dict(action="BUY (LONG)", entry=100.0, stop_loss=95.0, take_profit=105.0, confidence=90,
                max_hold_minutes=5, size=1.0, scalp=True, status="OPEN")
    main.engine.paper.trade = dict(id="x", side="LONG", status="OPEN", entry=100.0, stop_loss=95.0, take_profit=105.0,
                                   size=1.0, confidence=90, opened_ms=1, created_ms=1, exit_by_ms=10 ** 15,
                                   hold_ms=None, last_price=100.0, pnl_pct=0.0, pnl_usd=0.0)
    r = client.post("/api/predict")
    assert r.status_code == 409 and "still running" in r.json()["detail"]
    main.engine.paper.trade = None  # once closed, predicting is allowed again (stream starts)
    main.engine.predict_steps = lambda: iter([{"id": "result", "status": "done"}])
    r = client.post("/api/predict")
    assert r.status_code == 200 and json.loads(r.text.strip())["id"] == "result"


def test_favicon_served(client):
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg")


class _Resp:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._d


def test_get_retries_timeouts_then_succeeds(monkeypatch):
    calls = []

    def fake(url, **kw):
        calls.append(1)
        if len(calls) < 3:
            raise requests.Timeout()
        return _Resp(200, {"ok": 1})
    monkeypatch.setattr(sources.requests, "get", fake)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    assert sources._get("http://x") == {"ok": 1} and len(calls) == 3


def test_get_retries_5xx_and_gives_up(monkeypatch):
    calls = []
    monkeypatch.setattr(sources.requests, "get", lambda url, **kw: calls.append(1) or _Resp(503))
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    with pytest.raises(requests.HTTPError):
        sources._get("http://x")
    assert len(calls) == 3


def test_get_does_not_retry_4xx(monkeypatch):
    calls = []
    monkeypatch.setattr(sources.requests, "get", lambda url, **kw: calls.append(1) or _Resp(400))
    with pytest.raises(requests.HTTPError):
        sources._get("http://x")
    assert len(calls) == 1
