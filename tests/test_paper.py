import pytest
from app.paper import PaperTrader

PLAN = dict(action="BUY (LONG)", entry=100.0, stop_loss=97.0, exit_tp=105.0, position_size=2.0,
            confidence=96, enter_at_ms=0, exit_by_ms=60_000)


def trader(tmp_path):
    return PaperTrader(tmp_path, fee_pct=0.0)


def test_take_profit_closes_and_logs(tmp_path):
    t = trader(tmp_path)
    t.open(PLAN, 100.0, 0)
    assert t.trade["status"] == "OPEN"
    assert t.update(102, 1000) is None
    row = t.update(105.5, 2000)
    assert row["reason"] == "Take-profit hit" and float(row["pnl_usd"]) == 11.0
    assert t.trade is None and t.snapshot()["stats"]["wins"] == 1


def test_stop_loss_and_time_stop(tmp_path):
    t = trader(tmp_path)
    t.open(PLAN, 100.0, 0)
    assert t.update(96.9, 1000)["reason"] == "Stop-loss hit"
    t.open(PLAN, 100.0, 0)
    assert t.update(101, 61_000)["reason"] == "Time-stop reached"


def test_pending_fills_on_pullback_and_one_trade_at_a_time(tmp_path):
    t = trader(tmp_path)
    t.open(PLAN, 103.0, 0)
    assert t.trade["status"] == "PENDING"
    with pytest.raises(RuntimeError):
        t.open(PLAN, 103.0, 0)
    t.update(99.5, 1000)
    assert t.trade["status"] == "OPEN"


def test_no_trade_plan_rejected(tmp_path):
    with pytest.raises(ValueError):
        trader(tmp_path).open(dict(action="NO TRADE"), 100.0, 0)


def test_market_plan_fills_at_live_price_with_same_distances(tmp_path):
    t = trader(tmp_path)
    t.open(dict(PLAN, active=True), 100.4, 0)
    tr = t.trade
    assert tr["status"] == "OPEN" and tr["entry"] == 100.4
    assert round(tr["stop_loss"], 2) == 97.4 and round(tr["take_profit"], 2) == 105.4
