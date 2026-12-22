from app.signal_logic import compute_signal, news_label

BASE = dict(price=100, ema7=99, ema25=98, macd_hist=1, rsi=60, rsi_prev=55,
            atr=2, volume=10, volume_avg10=5)


def test_buy_with_sl_tp():
    s = compute_signal(BASE)
    assert s["signal"] == "BUY" and s["score"] == 4
    assert s["stop_loss"] == 97 and s["take_profit"] == 105


def test_bearish_news_blocks_buy():
    assert compute_signal(BASE, "bearish")["signal"] == "WAIT"


def test_bullish_news_blocks_sell():
    sell = dict(BASE, price=90, ema7=95, ema25=98, macd_hist=-1, rsi=40, rsi_prev=45)
    assert compute_signal(sell, "bullish")["signal"] == "WAIT"
    s = compute_signal(sell)
    assert s["signal"] == "SELL" and s["stop_loss"] == 93 and s["take_profit"] == 85


def test_low_volume_and_overbought_block():
    assert compute_signal(dict(BASE, volume=1))["signal"] == "WAIT"
    assert compute_signal(dict(BASE, rsi=80))["signal"] == "WAIT"


def test_three_of_four_is_enough():
    assert compute_signal(dict(BASE, macd_hist=-1))["signal"] == "BUY"
    assert compute_signal(dict(BASE, macd_hist=-1, rsi_prev=65))["signal"] == "WAIT"


def test_news_label_thresholds():
    assert news_label(0.3) == "bullish" and news_label(-0.3) == "bearish"
    assert news_label(0.1) == "neutral" and news_label(None) == "neutral"
