"""Support and resistance from swing highs/lows, clustered into zones and ranked by how often price reacted there.
Method (deliberately simple and explainable):
  1. A swing high/low is a candle whose high/low is the extreme of the `window` candles on each side.
  2. Swings closer together than a tolerance (0.4 ATR, at least 0.08% of price) are merged into one zone.
  3. Strength = number of touches (+1 if touched in the last 40 candles). 1 = weak, 2 = moderate, 3 = strong.
  4. The highest high and lowest low of the closed candles, and round numbers (multiples of `round_step`), are added too.
Levels are context for the trader, not predictions: they were not backtested as a trading edge."""
import numpy as np
import pandas as pd


def _cluster(points, tol):
    """points: [(price, idx)] -> list of zones {price, lo, hi, touches, last}."""
    zones = []
    for p, i in sorted(points):
        if zones and p - zones[-1]["_sum"] / zones[-1]["touches"] <= tol:
            z = zones[-1]
            z["_sum"] += p
            z["touches"] += 1
            z["hi"] = p
            z["last"] = max(z["last"], i)
        else:
            zones.append({"_sum": p, "touches": 1, "lo": p, "hi": p, "last": i})
    for z in zones:
        z["price"] = z.pop("_sum") / z["touches"]
    return zones


def find_levels(df: pd.DataFrame, atr: float, price: float, window: int = 3,
                max_each: int = 3, round_step: float = 50.0) -> dict:
    """df: open/high/low/close/volume, oldest first, last row = live candle (ignored for swings)."""
    hi, lo = df["high"].to_numpy(float), df["low"].to_numpy(float)
    n = len(df)
    tol = max(0.4 * (atr or 0), price * 0.0008)
    pts = []
    for i in range(window, n - 1 - window):  # the live candle is excluded
        if hi[i] == hi[i - window:i + window + 1].max():
            pts.append((hi[i], i))
        if lo[i] == lo[i - window:i + window + 1].min():
            pts.append((lo[i], i))
    zones = _cluster(pts, tol)
    for z in zones:
        z["kind"] = "swing"
        z["score"] = z["touches"] + (1 if z["last"] >= n - 40 else 0)
    # range extremes of the closed candles
    for val, kind in ((hi[:-1].max(), "range high"), (lo[:-1].min(), "range low")):
        if not any(abs(z["price"] - val) <= tol for z in zones):
            zones.append({"price": float(val), "lo": float(val), "hi": float(val), "touches": 1, "last": n - 1,
                          "kind": kind, "score": 2})
    # round numbers close to price (psychological levels)
    base = round(price / round_step) * round_step
    for k in (-2, -1, 0, 1, 2):
        v = base + k * round_step
        if abs(v - price) <= 6 * (atr or price * 0.005) and not any(abs(z["price"] - v) <= tol for z in zones):
            zones.append({"price": float(v), "lo": float(v), "hi": float(v), "touches": 0, "last": 0,
                          "kind": "round", "score": 1})

    def item(z):
        s = 3 if z["score"] >= 5 else 2 if z["score"] >= 3 else 1
        d = z["price"] - price
        return {"price": round(float(z["price"]), 2), "zone": [round(float(z["lo"]), 2), round(float(z["hi"]), 2)],
                "touches": int(z["touches"]), "strength": s, "kind": z["kind"],
                "dist": round(float(d), 2), "dist_atr": round(float(d / atr), 2) if atr else None}

    margin = tol / 2  # a level this close to price counts as "at" price, on neither side
    below = sorted((z for z in zones if z["price"] < price - margin), key=lambda z: price - z["price"])
    above = sorted((z for z in zones if z["price"] > price + margin), key=lambda z: z["price"] - price)
    out = {"supports": [item(z) for z in below[:max_each]],
           "resistances": [item(z) for z in above[:max_each]]}
    out["setups"] = sr_setups(out, atr, price)
    return out


def sr_setups(levels: dict, atr: float, price: float, buffer_atr: float = 0.3) -> dict:
    """Two level-based ideas, both drawn from the nearest support and resistance:
      BUY  : enter at the nearest support, stop just below it, target the nearest resistance.
      SELL : enter at the nearest resistance, stop just above it, target the nearest support.
    Context only: these are not confidence-gated and have not been back-tested."""
    sup, res = levels.get("supports") or [], levels.get("resistances") or []
    out = {"buy": None, "sell": None}
    if not sup or not res:
        return out
    buf = max(buffer_atr * (atr or 0), price * 0.0004)   # room beyond the level so a wick does not stop you out
    s1, r1 = sup[0], res[0]

    def build(entry_lv, stop, target, side):
        entry = entry_lv["price"]
        risk, reward = abs(entry - stop), abs(target - entry)
        if risk <= 0 or reward <= 0:
            return None
        return {"side": side, "entry": round(entry, 2), "stop": round(stop, 2), "target": round(target, 2),
                "risk": round(risk, 2), "reward": round(reward, 2), "rr": round(reward / risk, 2),
                "strength": entry_lv["strength"], "touches": entry_lv["touches"],
                "away": round(entry - price, 2)}          # how far price is from the entry (negative = below price)

    out["buy"] = build(s1, s1["zone"][0] - buf, r1["price"], "BUY")
    out["sell"] = build(r1, r1["zone"][1] + buf, s1["price"], "SELL")
    return out


STRENGTH = {1: "weak", 2: "moderate", 3: "strong"}


def trade_notes(side: str, entry: float, target: float, stop: float, levels: dict | None) -> list[str]:
    """Plain-language notes on how support/resistance sit around a trade (informational only)."""
    if not levels:
        return []
    long = side.upper() == "LONG"
    notes = []
    # levels that block the way to the target (resistance for a long, support for a short)
    ahead = levels["resistances"] if long else levels["supports"]
    blocking = ([l for l in ahead if entry < l["price"] < target] if long
                else [l for l in ahead if target < l["price"] < entry])
    if blocking:
        b = blocking[0]
        notes.append(f"{'Resistance' if long else 'Support'} {b['price']:.2f} ({STRENGTH[b['strength']]}, {b['touches']} touches) "
                     f"sits before your target {target:.2f}. Price may stall or reverse there; consider taking profit near it.")
    else:
        notes.append(f"No {'resistance' if long else 'support'} found between entry and target: the path looks clear.")
    # levels that protect the stop (support below a long's stop side, resistance above a short's)
    behind = levels["supports"] if long else levels["resistances"]
    guard = [l for l in behind if (stop < l["price"] < entry)] if long else [l for l in behind if (entry < l["price"] < stop)]
    if guard:
        g = guard[0]
        notes.append(f"{'Support' if long else 'Resistance'} {g['price']:.2f} ({STRENGTH[g['strength']]}) sits between entry and stop. "
                     "If it holds, the trade is protected; if it breaks, expect a fast move to your stop.")
    else:
        notes.append("No level between entry and stop: the stop is in open space.")
    return notes
