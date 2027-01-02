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


# ---------------- closing when there is no live price
def test_close_without_any_price_is_a_clear_400_not_a_crash(client, monkeypatch):
    from app import main
    client.post("/api/my/open", json=LONG)
    monkeypatch.setitem(main.engine.state, "price", None)
    r = client.post("/api/my/close", json={"exit_price": ""})
    assert r.status_code == 400 and "exit price" in r.json()["detail"].lower()
    assert main.engine.my.trade is not None                      # still open: nothing was half-closed
    r = client.post("/api/my/close", json={"exit_price": "1525.34"})   # giving the price works without a live feed
    assert r.status_code == 200 and r.json()["trade"] is None


def test_unexpected_errors_come_back_as_json(client, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    client.post("/api/my/open", json=LONG)
    monkeypatch.setattr(main.engine.my, "close", lambda *a, **k: 1 / 0)      # something unforeseen blows up inside the route
    quiet = TestClient(main.app, raise_server_exceptions=False)
    quiet.cookies.update(client.cookies)
    r = quiet.post("/api/my/close", json={"exit_price": "101"})
    assert r.status_code == 500 and r.headers["content-type"].startswith("application/json")
    assert "Something went wrong" in r.json()["detail"] and "(ZeroDivisionError)" in r.json()["detail"]
    assert "by zero" not in r.text                                    # the type is shown, the message is not


def test_damaged_rows_in_the_record_do_not_break_the_page(client, tmp_path):
    client.post("/api/my/open", json=LONG)
    assert client.post("/api/my/close", json={"exit_price": "103"}).status_code == 200
    log = main.engine.my.log
    with log.open("a", encoding="utf-8", newline="") as f:          # garbage the way a half-written/old file could look
        f.write("bad,LONG,,,,notanumber,,,,,,,,\n")
        f.write("x,SHORT,2027-01-01 00:00:00,,,100,,,,,,Closed by you,,\n")
        f.write(",,,,,,,,,,,,,\n")
    r = client.get("/api/my/state")
    assert r.status_code == 200 and r.json()["stats"]["trades"] == 1    # only the good row counts
    client.post("/api/my/open", json=LONG)
    assert client.post("/api/my/close", json={"exit_price": "104"}).status_code == 200


def test_close_still_works_if_the_record_folder_vanished(tmp_path):
    """A host can wipe or recreate its data folder while a trade is live; closing must recreate it, not crash."""
    import shutil
    from app.paper import PaperTrader
    root = tmp_path / "data_root"
    p = PaperTrader(root, fee_pct=0.0, log_name="my_trades_log.csv", state_name="my_trade.json")
    p.open_manual("LONG", 100.0, 105.0, 97.0, 1.0, 50, 100.0, 1_000_000, {})
    shutil.rmtree(root)                                           # the folder disappears while the trade is live
    row = p.close(103.0, 2_000_000, "Closed by you")
    assert row["exit"] == 103.0 and p.trade is None
    assert p.log.exists() and p.snapshot()["stats"]["trades"] == 1
