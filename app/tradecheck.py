"""Check a trade the USER entered: should they hold or close? Pure function, easy to test.
Probability is a random-walk (gambler's-ruin) estimate: P(hit target first) = distance_to_stop / total_range.
Indicators are used only for the hold/close advice, because testing found no reliable drift to add to it."""
import math

from .levels import trade_notes


def _confidence(side, net, rsi, volume_ok, p):
    """0-100 market confidence for THIS trade: trend alignment 45 + volume 15 + RSI room 15 + odds 25."""
    room = (75 - rsi) if side == "LONG" else (rsi - 25)
    f = [("Trend votes with you", round((net + 4) / 8 * 45), 45),
         ("Volume above average", 15 if volume_ok else 0, 15),
         ("RSI has room to run", 15 if room > 15 else 7 if room > 0 else 0, 15),
         ("Target vs stop distance", round(p * 25), 25)]
    score = sum(x[1] for x in f)
    level = "HIGH" if score >= 75 else "MEDIUM" if score >= 50 else "LOW"
    return score, level, [{"label": a, "points": b, "max": c} for a, b, c in f]


def _close_confidence(conf, p, verdict):
    """0-100: how strongly the bot says to CLOSE now (100 = exit immediately, 0 = no reason to close).
    Base is the opposite of how good the trade looks (market confidence 60% + odds 40%), floored by the verdict."""
    base = 100 - (0.6 * conf + 0.4 * p * 100)
    floor = {"CLOSE NOW": 80, "CLOSE SOON": 65, "CLOSE NEAR TARGET": 60}.get(verdict, 0)
    c = round(max(0, min(100, max(base, floor))))
    return c, "HIGH" if c >= 70 else "MEDIUM" if c >= 40 else "LOW"


def analyze(side: str, entry: float, target: float, stop: float | None, price: float,
            ind: dict | None, sig: dict | None, sigma: float | None) -> dict:
    side = side.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("Side must be LONG or SHORT")
    s = 1 if side == "LONG" else -1
    if s * (target - entry) <= 0:
        raise ValueError(f"For a {side}, the exit target must be {'above' if s == 1 else 'below'} the entry")
    if stop is None:
        stop = entry - s * abs(target - entry)  # default 1:1
    if s * (entry - stop) <= 0:
        raise ValueError(f"For a {side}, the stop must be {'below' if s == 1 else 'above'} the entry")

    pnl = s * (price - entry)
    to_target, to_stop = s * (target - price), s * (price - stop)
    out = {"side": side, "entry": entry, "target": target, "stop": stop, "price": price,
           "pnl_points": round(pnl, 2) + 0.0, "pnl_pct": round(pnl / entry * 100, 3) + 0.0,
           "to_target": round(to_target, 2), "to_stop": round(to_stop, 2),
           "progress": round(max(0, min(1, to_stop / (to_stop + to_target))) * 100) if to_stop + to_target > 0 else 100,
           "p_target": None, "eta_minutes": None, "notes": []}

    if to_target <= 0:
        return {**out, "verdict": "CLOSE NOW", "tone": "good", "p_target": 100,
                "confidence": 100, "confidence_level": "HIGH", "factors": [],
                "close_confidence": 100, "close_level": "HIGH",
                "reason": "Your target price has been reached. Take the profit."}
    if to_stop <= 0:
        return {**out, "verdict": "CLOSE NOW", "tone": "bad", "p_target": 0,
                "confidence": 0, "confidence_level": "LOW", "factors": [],
                "close_confidence": 100, "close_level": "HIGH",
                "reason": "Price has reached your stop level. Exit to limit the loss."}

    p = to_stop / (to_stop + to_target)
    out["p_target"] = round(p * 100)
    if sigma and sigma > 0:  # expected time to hit either barrier = a*b / sigma^2 (in 15m candles)
        out["eta_minutes"] = round(min(math.ceil(to_target * to_stop / sigma ** 2), 96) * 15)

    net = s * sig["score"] if sig else 0           # +4 = all 4 votes with you, -4 = all against
    rsi = ind["rsi"] if ind else 50
    atr = ind["atr"] if ind else 0
    conf, level, factors = _confidence(side, net, rsi, bool(sig and sig.get("volume_ok")), p)
    exhausted = (side == "LONG" and rsi >= 75) or (side == "SHORT" and rsi <= 25)
    if atr and pnl >= atr:
        out["notes"].append(f"You are up {pnl:.1f} points (>= 1 ATR). Consider moving your stop to {entry:.2f} (breakeven).")

    out["notes"].extend(trade_notes(side, entry, target, stop, (ind or {}).get("levels")))
    if net <= -2:
        verdict, tone, reason = "CLOSE NOW", "bad", ("Momentum has turned against you (3+ of 4 trend votes). "
                                                      + ("Lock in the profit." if pnl > 0 else "Cut the loss before it grows."))
    elif exhausted and pnl > 0:
        verdict, tone, reason = "CLOSE SOON", "warn", f"RSI(6) is {rsi:.0f}, a stretched move that often reverses. Secure the profit."
    elif out["progress"] >= 85:
        verdict, tone, reason = "CLOSE NEAR TARGET", "warn", "You are most of the way to your target. Don't give it back; consider closing."
    elif net >= 2:
        verdict, tone, reason = "HOLD", "good", "Momentum is with your trade (3+ of 4 trend votes)."
    else:
        verdict, tone, reason = "HOLD (WATCH)", "neutral", "Signals are mixed. Keep your stop in place and watch."
    cc, cl = _close_confidence(conf, p, verdict)
    return {**out, "verdict": verdict, "tone": tone, "reason": reason, "close_confidence": cc, "close_level": cl,
            "confidence": conf, "confidence_level": level, "factors": factors,
            "predicted_exit": "TARGET" if p >= 0.5 else "STOP"}
