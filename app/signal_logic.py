"""Signal rules from the PRD. Pure functions: no I/O, easy to test and backtest."""


def news_label(score: float | None, bull: float = 0.2, bear: float = -0.2) -> str:
    if score is None:
        return "neutral"
    if score > bull:
        return "bullish"
    if score < bear:
        return "bearish"
    return "neutral"


def compute_signal(ind: dict, news: str = "neutral", sl_atr: float = 1.5, tp_atr: float = 2.5,
                   min_score: int = 2) -> dict:
    # PRD says "3 of 4 votes agree" = sum of +-1 votes >= 2 (a sum of 3 is impossible with 4 votes).
    votes = {
        "price_vs_ema7": 1 if ind["price"] > ind["ema7"] else -1,
        "ema7_vs_ema25": 1 if ind["ema7"] > ind["ema25"] else -1,
        "macd_hist": 1 if ind["macd_hist"] > 0 else -1,
        "rsi_direction": 1 if ind["rsi"] > ind["rsi_prev"] else -1,
    }
    score = sum(votes.values())
    volume_ok = ind["volume"] > ind["volume_avg10"]

    signal, reason = "WAIT", f"Fewer than 3 of 4 votes agree"
    if score >= min_score:
        if ind["rsi"] >= 75:
            reason = "RSI(6) overbought (>= 75)"
        elif not volume_ok:
            reason = "Volume below 10-candle average"
        elif news == "bearish":
            reason = "BUY blocked by bearish news"
        else:
            signal, reason = "BUY", "Trend votes agree"
    elif score <= -min_score:
        if ind["rsi"] <= 25:
            reason = "RSI(6) oversold (<= 25)"
        elif not volume_ok:
            reason = "Volume below 10-candle average"
        elif news == "bullish":
            reason = "SELL blocked by bullish news"
        else:
            signal, reason = "SELL", "Trend votes agree"

    out = {"signal": signal, "score": score, "votes": votes, "volume_ok": volume_ok,
           "reason": reason, "stop_loss": None, "take_profit": None}
    entry, a = ind["price"], ind["atr"]
    if signal == "BUY":
        out["stop_loss"], out["take_profit"] = entry - sl_atr * a, entry + tp_atr * a
    elif signal == "SELL":
        out["stop_loss"], out["take_profit"] = entry + sl_atr * a, entry - tp_atr * a
    return out


def outlook(ind: dict, sig: dict, news: str = "neutral", sl_atr: float = 1.5, tp_atr: float = 2.5) -> dict:
    """Trade plan + setup strength (0-100). A heuristic, NOT a probability of profit."""
    score = sig["score"]
    bias = "LONG" if score > 0 else "SHORT" if score < 0 else "NEUTRAL"
    long = bias == "LONG"
    strength = abs(score) / 4 * 60
    strength += 15 if sig["volume_ok"] else 0
    room = (75 - ind["rsi"]) if long else (ind["rsi"] - 25)
    strength += 15 if room > 15 else 7 if room > 0 else 0
    strength += 10 if news == ("bullish" if long else "bearish") else 5 if news == "neutral" else 0
    if bias == "NEUTRAL":
        strength = 0
    waiting = []
    if bias != "NEUTRAL" and sig["signal"] == "WAIT":
        if abs(score) < 2:
            waiting.append("at least 3 of 4 trend votes to agree")
        if not sig["volume_ok"]:
            waiting.append("volume above the 10-candle average")
        if room <= 0:
            waiting.append("RSI(6) to cool off" if long else "RSI(6) to recover")
        if news == ("bearish" if long else "bullish"):
            waiting.append("news to stop opposing the trade")
    a, e = ind["atr"], ind["price"]
    plan = None
    if bias != "NEUTRAL":
        s = 1 if long else -1
        plan = {"side": "BUY" if long else "SELL", "entry": e, "stop_loss": e - s * sl_atr * a,
                "take_profit": e + s * tp_atr * a, "risk_reward": round(tp_atr / sl_atr, 2),
                "active": sig["signal"] != "WAIT"}
    return {"bias": bias, "strength": round(strength), "waiting_for": waiting, "plan": plan}


def gated_signal(ind: dict, news: str, cfg: dict) -> tuple[dict, dict]:
    """Signal + outlook, where a BUY/SELL is only allowed when confidence >= cfg['min_confidence']."""
    args = (cfg["sl_atr"], cfg["tp_atr"])
    sig = compute_signal(ind, news, *args, cfg["min_score"])
    out = outlook(ind, sig, news, *args)
    need = cfg.get("min_confidence", 0)
    if sig["signal"] != "WAIT" and out["strength"] < need:
        sig = {**sig, "signal": "WAIT", "stop_loss": None, "take_profit": None,
               "reason": f"Confidence {out['strength']}% is below the required {need}%"}
        out = outlook(ind, sig, news, *args)
    if out["bias"] != "NEUTRAL" and out["strength"] < need:
        out["waiting_for"].append(f"confidence of {need}%+ (now {out['strength']}%)")
    return apply_scalp_levels(ind, sig, out, cfg)


def apply_scalp_levels(ind: dict, sig: dict, out: dict, cfg: dict) -> tuple[dict, dict]:
    """Scalp mode: replace ATR-based SL/TP with fixed point distances (e.g. TP 5 / SL 5 points)."""
    tp_pts = cfg.get("scalp_tp_points", 0)
    if not tp_pts:
        return sig, out
    sl_pts = cfg.get("scalp_sl_points") or tp_pts
    price = ind["price"]
    if sig["signal"] != "WAIT":
        s = 1 if sig["signal"] == "BUY" else -1
        sig = {**sig, "stop_loss": price - s * sl_pts, "take_profit": price + s * tp_pts}
    if out.get("plan"):
        s = 1 if out["plan"]["side"] == "BUY" else -1
        e = out["plan"]["entry"]
        out["plan"].update(stop_loss=e - s * sl_pts, take_profit=e + s * tp_pts,
                           risk_reward=round(tp_pts / sl_pts, 2))
    return sig, out
