"""Walk-forward tuning on ~6 months of candles: fit on the first 4 months, test on the last 2.
Usage: python tune.py [days=180]   (news assumed neutral; costs = fees + slippage per round trip)"""
import itertools
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from app.config import load_config
from app.indicators import atr, ema, rsi

import os
COST_PCT = float(os.environ.get("COST_PCT", 0.10))  # round-trip fees+slippage in % (taker 0.05%/side)
cfg = load_config()
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 180
STEP_MS = 15 * 60_000


def download(symbol, days):
    path = Path("data") / f"{symbol}_15m_{days}d.csv"
    if path.exists():
        return pd.read_csv(path)
    end = int(time.time() * 1000)
    start = end - days * 86_400_000
    rows = []
    while start < end:
        r = requests.get("https://fapi.binance.com/fapi/v1/klines", timeout=15,
                         params={"symbol": symbol, "interval": "15m", "startTime": start, "limit": 1500})
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        rows += data
        start = data[-1][0] + STEP_MS
        time.sleep(0.2)
    df = pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "volume",
                                     "ct", "qv", "n", "tb", "tq", "ig"])
    df = df[["open_time", "open", "high", "low", "close", "volume"]].astype(float)
    df = df.drop_duplicates("open_time").reset_index(drop=True)
    df.to_csv(path, index=False)
    return df


def features(df):
    c = df["close"]
    e7, e25 = ema(c, 7), ema(c, 25)
    macd = ema(c, 12) - ema(c, 26)
    hist = macd - ema(macd, 9)
    r = rsi(c, 6)
    votes = (np.where(c > e7, 1, -1) + np.where(e7 > e25, 1, -1)
             + np.where(hist > 0, 1, -1) + np.where(r > r.shift(), 1, -1))
    vol_ok = (df["volume"] > df["volume"].shift(1).rolling(10).mean()).to_numpy()
    return dict(score=votes, rsi=r.to_numpy(), vol_ok=vol_ok, atr=atr(df, 14).to_numpy(),
                close=c.to_numpy(), high=df["high"].to_numpy(), low=df["low"].to_numpy())


def strength(f, long):
    room = (75 - f["rsi"]) if long else (f["rsi"] - 25)
    return (np.abs(f["score"]) / 4 * 60 + 15 * f["vol_ok"]
            + np.where(room > 15, 15, np.where(room > 0, 7, 0)) + 5)  # +5 = neutral news


def simulate(f, lo, hi, min_score, min_conf, sl_atr, tp_atr):
    n = len(f["close"])
    ok = (~np.isnan(f["rsi"])) & (~np.isnan(f["atr"])) & f["vol_ok"]
    long_sig = ok & (f["score"] >= min_score) & (f["rsi"] < 75) & (strength(f, True) >= min_conf)
    short_sig = ok & (f["score"] <= -min_score) & (f["rsi"] > 25) & (strength(f, False) >= min_conf)
    hold = math.ceil(tp_atr ** 2)
    pnl, i = [], max(lo, 60)
    while i < min(hi, n - 1):
        side = 1 if long_sig[i] else -1 if short_sig[i] else 0
        if not side:
            i += 1
            continue
        entry, a = f["close"][i], f["atr"][i]
        sl, tp = entry - side * sl_atr * a, entry + side * tp_atr * a
        exit_px, j = None, i
        for j in range(i + 1, min(i + hold, n - 1) + 1):
            hit_sl = f["low"][j] <= sl if side == 1 else f["high"][j] >= sl
            hit_tp = f["high"][j] >= tp if side == 1 else f["low"][j] <= tp
            if hit_sl:
                exit_px = sl; break
            if hit_tp:
                exit_px = tp; break
        if exit_px is None:
            exit_px = f["close"][j]
        pnl.append(side * (exit_px - entry) / entry * 100 - COST_PCT)
        i = j + 1
    return np.array(pnl)


def stats(p):
    if len(p) == 0:
        return dict(trades=0, win=0.0, pf=0.0, net=0.0, dd=0.0)
    gp, gl = p[p > 0].sum(), -p[p < 0].sum()
    curve = p.cumsum()
    return dict(trades=len(p), win=(p > 0).mean() * 100, pf=gp / gl if gl else 99.0,
                net=p.sum(), dd=(np.maximum.accumulate(curve) - curve).max())


def fmt(s):
    return f"{s['trades']:>4} trades | win {s['win']:5.1f}% | PF {s['pf']:4.2f} | net {s['net']:+7.2f}% | maxDD {s['dd']:5.2f}%"


def main():
    df = download(cfg["symbol"], DAYS)
    f = features(df)
    n = len(df)
    split = int(n * 2 / 3)
    d0, d1, d2 = (pd.to_datetime(df.open_time.iloc[k], unit="ms").date() for k in (0, split, n - 1))
    print(f"{n} candles | train {d0} -> {d1} | test {d1} -> {d2} | cost {COST_PCT}% per trade\n")

    grid = itertools.product([2, 4], [0, 60, 75, 87, 95], [1.0, 1.5, 2.0], [1.5, 2.0, 2.5, 3.0, 4.0])
    res = []
    for ms, mc, sl, tp in grid:
        tr = stats(simulate(f, 0, split, ms, mc, sl, tp))
        te = stats(simulate(f, split, n, ms, mc, sl, tp))
        res.append(((ms, mc, sl, tp), tr, te))

    base = (cfg["min_score"], cfg["min_confidence"], cfg["sl_atr"], cfg["tp_atr"])
    print(f"CURRENT settings {base}")
    print("  train:", fmt(stats(simulate(f, 0, split, *base))))
    print("  test :", fmt(stats(simulate(f, split, n, *base))), "\n")

    elig = [r for r in res if r[1]["trades"] >= 30]
    elig.sort(key=lambda r: r[1]["net"], reverse=True)
    print("TOP 5 on TRAIN (min 30 trades) and how they did on the unseen TEST period")
    print("params = (min_score, min_confidence, sl_atr, tp_atr)")
    for p, tr, te in elig[:5]:
        print(f"{p}\n   train: {fmt(tr)}\n   test : {fmt(te)}")
    pos = sum(1 for r in res if r[2]["trades"] >= 10 and r[2]["net"] > 0)
    tot = sum(1 for r in res if r[2]["trades"] >= 10)
    print(f"\nOf {tot} setups with >=10 test trades, {pos} were profitable on the unseen test period.")


if __name__ == "__main__":
    main()
