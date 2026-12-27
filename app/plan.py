"""Next-trend and trade-plan builder. Rule-based heuristics, not predictions."""
import math
import time

from .levels import trade_notes


def interval_ms(interval: str) -> int:
    n, unit = int(interval[:-1]), interval[-1]
    return n * {"m": 60_000, "h": 3_600_000, "d": 86_400_000}[unit]


def trend_info(ind: dict) -> dict:
    gap = (ind["ema7"] - ind["ema25"]) / ind["atr"] if ind["atr"] else 0
    up = ind["ema7"] > ind["ema25"] and ind["macd_hist"] > 0
    down = ind["ema7"] < ind["ema25"] and ind["macd_hist"] < 0
    direction = "UPTREND" if up else "DOWNTREND" if down else "SIDEWAYS"
    strength = min(100, round(abs(gap) * 40 + (20 if up or down else 0)))
    return {"direction": direction, "strength": strength}


def confidence_level(pct: int) -> str:
    return "HIGH" if pct >= 75 else "MEDIUM" if pct >= 50 else "LOW"


def build_plan(ind: dict, sig: dict, out: dict, cfg: dict, now_ms: int | None = None) -> dict:
    """ind/sig/out: indicators, signal and outlook dicts for the current cycle."""
    now_ms = now_ms or int(time.time() * 1000)
    step = interval_ms(cfg["interval"])
    trend = trend_info(ind)
    plan = {"trend": trend, "action": "NO TRADE", "confidence": out["strength"],
            "confidence_level": confidence_level(out["strength"]),
            "support": ind["support"], "resistance": ind["resistance"],
            "waiting_for": out["waiting_for"]}
    if out["bias"] == "NEUTRAL":
        plan["note"] = "Votes are split. Stay out until 3 of 4 trend votes agree."
        return plan

    need = cfg.get("min_confidence", 0)
    if out["strength"] < need:
        plan["note"] = (f"No trade: confidence {out['strength']}% is below the required {need}%. "
                        "Waiting for a stronger setup.")
        return plan

    long = out["bias"] == "LONG"
    s = 1 if long else -1
    # fast_entry: take the plan at market right away once it passes the confidence gate
    active = sig["signal"] != "WAIT" or bool(cfg.get("fast_entry"))
    price, atr = ind["price"], ind["atr"]
    next_close = ind["candle_open_ms"] + step

    if active:
        entry, enter_at, mode = price, now_ms, ("NOW (fast entry)" if sig["signal"] == "WAIT" else "NOW (market)")
    else:
        # wait for a pullback to EMA(7) when price has run away from it, else re-check at candle close
        entry = ind["ema7"] if (price - ind["ema7"]) * s > 0.3 * atr else price
        enter_at, mode = next_close, "After this candle closes (re-check)"
    tp_pts = cfg.get("scalp_tp_points", 0)
    if tp_pts:  # scalp mode: fixed point targets and a short time-stop
        sl_pts = cfg.get("scalp_sl_points") or tp_pts
        sl, tp = entry - s * sl_pts, entry + s * tp_pts
        hold_ms = cfg.get("scalp_max_hold_minutes", 30) * 60_000
        rr = round(tp_pts / sl_pts, 2)
    else:
        sl = entry - s * cfg["sl_atr"] * atr
        tp = entry + s * cfg["tp_atr"] * atr
        hold_ms = math.ceil(cfg["tp_atr"] ** 2) * step  # random-walk estimate: ~(TP in ATRs)^2 candles
        rr = round(cfg["tp_atr"] / cfg["sl_atr"], 2)
    hold = max(1, round(hold_ms / step))
    risk_amt = cfg["account_size"] * cfg["risk_pct"] / 100
    dist = abs(entry - sl)
    qty = risk_amt / dist if dist else 0
    plan.update({
        "action": "BUY (LONG)" if long else "SELL (SHORT)", "active": active,
        "enter_mode": mode, "enter_at_ms": enter_at,
        "exit_by_ms": enter_at + hold_ms, "max_hold_candles": hold,
        "max_hold_minutes": round(hold_ms / 60_000), "scalp": bool(tp_pts),
        "entry": entry, "exit_tp": tp, "stop_loss": sl,
        "risk_reward": rr,
        "risk_amount": round(risk_amt, 2), "position_size": round(qty, 4),
        "position_value": round(qty * entry, 2),
        "invalid_if": ("price closes below EMA(25) or the stop-loss is hit" if long
                       else "price closes above EMA(25) or the stop-loss is hit"),
        "note": "Exit at take-profit, stop-loss, or the time-stop, whichever comes first.",
        "sr_notes": trade_notes("LONG" if long else "SHORT", entry, tp, sl, ind.get("levels")),
        "levels": ind.get("levels"),
    })
    return plan
