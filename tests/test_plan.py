from app.plan import build_plan
from app.signal_logic import compute_signal, outlook

CFG = dict(interval="15m", sl_atr=1.5, tp_atr=2.5, account_size=1000, risk_pct=1.0,
           min_score=2, min_confidence=0, scalp_tp_points=0)
IND = dict(price=100, ema7=99, ema25=98, macd_hist=1, rsi=60, rsi_prev=55, atr=2,
           volume=10, volume_avg10=5, support=90, resistance=110, candle_open_ms=0)


def make(ind):
    sig = compute_signal(ind)
    return build_plan(ind, sig, outlook(ind, sig), CFG, now_ms=1000)


def test_active_buy_plan():
    p = make(IND)
    assert p["action"] == "BUY (LONG)" and p["active"] and p["enter_at_ms"] == 1000
    assert (p["entry"], p["stop_loss"], p["exit_tp"]) == (100, 97, 105)
    assert p["position_size"] == round(10 / 3, 4) and p["max_hold_candles"] == 7


def test_waiting_plan_enters_after_candle_close():
    p = make(dict(IND, volume=1))
    assert not p["active"] and p["enter_at_ms"] == 900_000


def test_neutral_is_no_trade():
    p = make(dict(IND, macd_hist=-1, rsi_prev=65))
    assert p["action"] == "NO TRADE"


def test_confidence_gate_blocks_low_confidence():
    from app.signal_logic import gated_signal
    cfg = dict(CFG, min_confidence=95)
    sig, out = gated_signal(dict(IND, rsi=72), "neutral", cfg)  # little RSI room -> below 95
    assert sig["signal"] == "WAIT" and "below the required 95%" in sig["reason"]
    assert build_plan(dict(IND, rsi=72), sig, out, cfg)["action"] == "NO TRADE"
    strong = dict(IND, rsi=55, rsi_prev=50)
    sig2, out2 = gated_signal(strong, "neutral", cfg)  # 4/4 votes, volume, RSI room, neutral news = 95
    assert out2["strength"] == 95 and sig2["signal"] == "BUY"


def test_scalp_mode_uses_fixed_points_and_short_hold():
    from app.signal_logic import gated_signal
    cfg = dict(CFG, scalp_tp_points=5, scalp_sl_points=5, scalp_max_hold_minutes=30)
    ind = dict(IND, rsi=55, rsi_prev=50)
    sig, out = gated_signal(ind, "neutral", cfg)
    assert sig["signal"] == "BUY" and sig["take_profit"] == 105 and sig["stop_loss"] == 95
    p = build_plan(ind, sig, out, cfg, now_ms=1000)
    assert (p["entry"], p["exit_tp"], p["stop_loss"]) == (100, 105, 95)
    assert p["exit_by_ms"] == 1000 + 30 * 60_000 and p["max_hold_minutes"] == 30 and p["risk_reward"] == 1.0
