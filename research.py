"""Deep analysis on ~6 months of 15m candles.
A) why the rule-based bot says WAIT   B) can a model find a real edge? (walk-forward, costs included)"""
import os
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from tune import download
from app.indicators import atr, ema, rsi

COST = float(os.environ.get("COST_PCT", 0.10))   # round-trip %, taker fees+slippage
K, H = 1.0, 8                                    # TP = SL = K*ATR, time-stop H candles (2h)
df = download("ETHUSDC", 180)
n = len(df)
c, h, l, v = df.close, df.high, df.low, df.volume
a = atr(df, 14)
r6, r14 = rsi(c, 6), rsi(c, 14)
macd = ema(c, 12) - ema(c, 26)
hist = macd - ema(macd, 9)

# ---------------- A) why WAIT ----------------
e7, e25 = ema(c, 7), ema(c, 25)
votes = (np.where(c > e7, 1, -1) + np.where(e7 > e25, 1, -1) + np.where(hist > 0, 1, -1) + np.where(r6 > r6.shift(), 1, -1))
vol_ok = (v > v.shift(1).rolling(10).mean())
agree = np.abs(votes) >= 2
rsi_blocked = ((votes >= 2) & (r6 >= 75)) | ((votes <= -2) & (r6 <= 25))
vol_blocked = agree & ~vol_ok & ~rsi_blocked
fire = agree & vol_ok & ~rsi_blocked
valid = r6.notna() & a.notna()
print("A) WHY THE BOT SAYS WAIT  (share of all 15m candles, last 6 months)")
print(f"   trend votes disagree (<3 of 4) : {(~agree & valid).sum() / valid.sum():6.1%}")
print(f"   blocked by RSI overbought/sold  : {(rsi_blocked & valid).sum() / valid.sum():6.1%}")
print(f"   blocked by low volume           : {(vol_blocked & valid).sum() / valid.sum():6.1%}")
print(f"   signal fires (before confidence): {(fire & valid).sum() / valid.sum():6.1%}")
print(f"   on 1 trade/signal that is ~{(fire & valid).sum() / (n / 96):.1f} signals per day\n")

# ---------------- B) model ----------------
atr_c = a / c * 100
F = pd.DataFrame({
    "ret1": c.pct_change(1) * 100 / atr_c, "ret3": c.pct_change(3) * 100 / atr_c,
    "ret6": c.pct_change(6) * 100 / atr_c, "ret12": c.pct_change(12) * 100 / atr_c,
    "d_e7": (c - e7) / a, "d_e25": (c - e25) / a, "d_e100": (c - ema(c, 100)) / a, "d_e400": (c - ema(c, 400)) / a,
    "macd": hist / a, "rsi6": r6, "rsi14": r14, "rsi6_chg": r6.diff(), "atr_pct": atr_c,
    "vol10": v / v.rolling(10).mean(), "vol50": v / v.rolling(50).mean(),
    "body": (c - df.open) / (h - l).replace(0, np.nan), "up_wick": (h - np.maximum(c, df.open)) / a,
    "lo_wick": (np.minimum(c, df.open) - l) / a, "d_hi20": (h.rolling(20).max() - c) / a, "d_lo20": (c - l.rolling(20).min()) / a,
    "hr_s": np.sin(2 * np.pi * pd.to_datetime(df.open_time, unit="ms").dt.hour / 24),
    "hr_c": np.cos(2 * np.pi * pd.to_datetime(df.open_time, unit="ms").dt.hour / 24),
})

def outcomes(side):
    """Return R multiple per candle: +K if TP first, -K if SL first, else marked-to-market at H."""
    R = np.full(n, np.nan)
    cl, hi, lo, at = c.to_numpy(), h.to_numpy(), l.to_numpy(), a.to_numpy()
    for i in range(n - H - 1):
        if np.isnan(at[i]):
            continue
        tp, sl = cl[i] + side * K * at[i], cl[i] - side * K * at[i]
        res = None
        for j in range(i + 1, i + H + 1):
            hit_sl = lo[j] <= sl if side == 1 else hi[j] >= sl
            hit_tp = hi[j] >= tp if side == 1 else lo[j] <= tp
            if hit_sl: res = -K; break
            if hit_tp: res = K; break
        R[i] = res if res is not None else side * (cl[i + H] - cl[i]) / at[i]
    return R

R_long, R_short = outcomes(1), outcomes(-1)
cost_R = (COST / 100 * c / a).to_numpy()  # cost expressed in ATR units
valid = F.notna().all(axis=1).to_numpy() & ~np.isnan(R_long)
t1, t2 = int(n * 0.50), int(n * 0.667)   # train 0-50%, validate 50-67%, test 67-100%
idx = np.arange(n)
tr, va, te = (valid & (idx < t1 - H)), (valid & (idx >= t1) & (idx < t2 - H)), (valid & (idx >= t2))

def fit(R):
    m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, l2_regularization=2.0, random_state=0)
    m.fit(F[tr], (R[tr] > 0).astype(int))
    return m

mL, mS = fit(R_long), fit(R_short)
pL, pS = mL.predict_proba(F.fillna(0))[:, 1], mS.predict_proba(F.fillna(0))[:, 1]

def evaluate(mask, thr):
    sig_l = mask & (pL >= thr) & (pL >= pS)
    sig_s = mask & (pS >= thr) & (pS > pL)
    pnl = np.concatenate([R_long[sig_l] - cost_R[sig_l], R_short[sig_s] - cost_R[sig_s]])
    if len(pnl) == 0:
        return None
    win = (pnl > 0).mean() * 100
    gp, gl = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    return dict(n=len(pnl), win=win, pf=gp / gl if gl else 99, avgR=pnl.mean(), perday=len(pnl) / (mask.sum() / 96))

print(f"B) MODEL (gradient boosting) - TP=SL={K} ATR, time-stop {H*15} min, cost {COST}%")
base = np.concatenate([R_long[te] - cost_R[te]])
print(f"   baseline 'always long' on test: win {(base > 0).mean()*100:.1f}%  avg {base.mean():+.3f} ATR/trade")
print(f"   {'thr':>5} | {'VALIDATION':^34} | {'TEST (never seen)':^34}")
for thr in (0.50, 0.52, 0.54, 0.56, 0.58, 0.60, 0.62):
    ev, et = evaluate(va, thr), evaluate(te, thr)
    f = lambda e: "no signals".center(34) if not e else f"{e['n']:4d} tr {e['perday']:4.1f}/d win {e['win']:4.1f}% PF {e['pf']:4.2f} avg {e['avgR']:+.3f}R"
    print(f"   {thr:5.2f} | {f(ev)} | {f(et)}")
