import pytest
from fastapi.testclient import TestClient

from app import main
from app.paper import PaperTrader


@pytest.fixture
def client(tmp_path):
    main.engine.my = PaperTrader(tmp_path, fee_pct=0.0, log_name="my_trades_log.csv", state_name="my_trade.json")
    main.engine.state.update(price=100.0, indicators=dict(rsi=55, atr=6.0), signal=dict(score=4, volume_ok=True))
    c = TestClient(main.app)  # no lifespan: background loop is not started
    c.post("/api/login", json={"username": main.engine.cfg["auth_user"],
                               "password": main.engine.cfg["auth_password"]})
    return c


LONG = dict(side="LONG", entry=100, target=105, stop=97, size=2)


def test_only_one_live_trade(client):
    assert client.post("/api/my/open", json=LONG).status_code == 200
    assert client.post("/api/my/open", json=LONG).status_code == 409
    s = client.get("/api/my/state").json()
    assert s["trade"]["side"] == "LONG" and s["analysis"]["verdict"].startswith("HOLD")


def test_close_records_history_then_next_trade_allowed(client):
    client.post("/api/my/open", json=LONG)
    r = client.post("/api/my/close", json={"exit_price": 103})
    assert r.status_code == 200 and r.json()["trade"] is None
    h = r.json()["history"][0]
    assert float(h["pnl_usd"]) == 6.0 and h["reason"] == "Closed by you"
    assert r.json()["stats"]["total_points"] == 3.0
    assert client.post("/api/my/open", json=LONG).status_code == 200
    assert client.post("/api/my/close", json={}).status_code == 200
    assert client.post("/api/my/close", json={}).status_code == 400   # nothing live


def test_auto_close_at_target_and_stop(client):
    client.post("/api/my/open", json=LONG)
    row = main.engine.my.update(105.2, 1000)
    assert row["reason"] == "Take-profit hit" and main.engine.my.trade is None
    client.post("/api/my/open", json=dict(LONG, side="SHORT", target=95, stop=103))
    assert main.engine.my.update(103.5, 2000)["reason"] == "Stop-loss hit"


def test_validation_and_login(client):
    assert client.post("/api/my/open", json=dict(LONG, target=95)).status_code == 400   # long target below entry
    assert client.post("/api/my/open", json=dict(LONG, entry="")).status_code == 400
    assert client.post("/api/my/open", json=dict(LONG, size=0)).status_code == 400
    assert TestClient(main.app).get("/api/my/state").status_code == 401
