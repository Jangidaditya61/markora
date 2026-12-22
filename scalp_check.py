"""Check fixed-point scalps (e.g. TP 5 pts / SL 5 pts, 30-min time-stop) on ~6 months of candles."""
import os
import sys
import numpy as np
from tune import COST_PCT, download, features, fmt, stats, strength
from app.config import load_config

cfg = load_config()
TP = float(sys.argv[1]) if len(sys.argv) > 1 else cfg["scalp_tp_points"]
SL = float(sys.argv[2]) if len(sys.argv) > 2 else cfg["scalp_sl_points"]
HOLD = max(1, round(cfg["scalp_max_hold_minutes"] / 15))


def sim(f, lo, hi, min_conf):
    n = len(f["close"])
    ok = (~np.isnan(f["rsi"])) & (~np.isnan(f["atr"])) & f["vol_ok"]
    lg = ok & (f["score"] >= 2) & (f["rsi"] < 75) & (strength(f, True) >= min_conf)
    sh = ok & (f["score"] <= -2) & (f["rsi"] > 25) & (strength(f, False) >= min_conf)
    pnl, i = [], max(lo, 60)
    while i < min(hi, n - 1):
        side = 1 if lg[i] else -1 if sh[i] else 0
        if not side:
            i += 1; continue
        e = f["close"][i]; sl, tp = e - side * SL, e + side * TP
        x, j = None, i
        for j in range(i + 1, min(i + HOLD, n - 1) + 1):
            hs = f["low"][j] <= sl if side == 1 else f["high"][j] >= sl
            ht = f["high"][j] >= tp if side == 1 else f["low"][j] <= tp
            if hs: x = sl; break
            if ht: x = tp; break
        if x is None: x = f["close"][j]
        pnl.append(side * (x - e) / e * 100 - COST_PCT)
        i = j + 1
    return np.array(pnl)


df = download(cfg["symbol"], 180)
f = features(df); n = len(df); split = int(n * 2 / 3)
print(f"Scalp TP {TP} pts / SL {SL} pts, time-stop {HOLD * 15} min, cost {COST_PCT}% | avg price {df.close.mean():.0f}"
      f" -> cost ~ {COST_PCT / 100 * df.close.mean():.2f} pts per trade")
for mc in (0, 60, 75, 87, 95):
    print(f"min_conf {mc:>2}  all 6mo: {fmt(stats(sim(f, 0, n, mc)))}")
    print(f"           test 2mo: {fmt(stats(sim(f, split, n, mc)))}")
