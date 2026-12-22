import pytest
from app.tradecheck import analyze

IND = dict(rsi=55, atr=6.0)
UP = dict(score=4)      # all four trend votes bullish
DOWN = dict(score=-4)


def test_long_hold_and_probability():
    r = analyze("LONG", 100, 110, 95, 100, IND, UP, 4.0)
    assert r["verdict"] == "HOLD" and r["p_target"] == 33          # 5 / (10+5)
    assert r["predicted_exit"] == "STOP" and r["eta_minutes"] is not None


def test_target_and_stop_reached():
    assert analyze("LONG", 100, 110, 95, 110.5, IND, UP, 4)["verdict"] == "CLOSE NOW"
    r = analyze("SHORT", 100, 90, 105, 105.2, IND, DOWN, 4)
    assert r["verdict"] == "CLOSE NOW" and r["tone"] == "bad"


def test_momentum_against_says_close():
    r = analyze("LONG", 100, 110, 95, 103, IND, DOWN, 4)
    assert r["verdict"] == "CLOSE NOW" and "profit" in r["reason"]


def test_exhausted_rsi_in_profit_and_breakeven_note():
    r = analyze("LONG", 100, 120, 95, 107, dict(rsi=80, atr=6.0), dict(score=0), 4)
    assert r["verdict"] == "CLOSE SOON" and any("breakeven" in n for n in r["notes"])


def test_short_default_stop_and_validation():
    r = analyze("SHORT", 100, 95, None, 100, IND, DOWN, 4)
    assert r["stop"] == 105 and r["p_target"] == 50
    with pytest.raises(ValueError):
        analyze("LONG", 100, 95, None, 100, IND, UP, 4)          # target below entry for a long
    with pytest.raises(ValueError):
        analyze("SHORT", 100, 95, 90, 100, IND, UP, 4)          # stop below entry for a short


def test_confidence_reflects_market_alignment():
    good = analyze("LONG", 100, 110, 95, 100, IND, dict(score=4, volume_ok=True), 4)
    bad = analyze("LONG", 100, 110, 95, 100, IND, dict(score=-4, volume_ok=False), 4)
    assert good["confidence"] > bad["confidence"]
    assert good["confidence_level"] in ("MEDIUM", "HIGH") and bad["confidence_level"] == "LOW"
    assert sum(f["points"] for f in good["factors"]) == good["confidence"]
    assert analyze("LONG", 100, 110, 95, 111, IND, UP, 4)["confidence"] == 100   # target already reached


def test_close_confidence_rises_when_trade_turns_bad():
    ind = {"rsi": 50, "atr": 3}
    good = analyze("LONG", 100, 110, 95, 104, ind, {"score": 4, "volume_ok": True}, 1)
    bad = analyze("LONG", 100, 110, 95, 96, ind, {"score": -4, "volume_ok": True}, 1)
    assert good["verdict"].startswith("HOLD") and bad["verdict"] == "CLOSE NOW"
    assert good["close_confidence"] < 40 <= 80 <= bad["close_confidence"]


def test_close_confidence_is_100_at_target_or_stop():
    assert analyze("LONG", 100, 110, 95, 111, None, None, None)["close_confidence"] == 100
    assert analyze("LONG", 100, 110, 95, 94, None, None, None)["close_confidence"] == 100
