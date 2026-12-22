"""Phase 3: backtest the signal rules on past Binance candles (news assumed neutral).
Usage: python backtest.py [candles]   (default 1500, max 1500)"""
import sys
import pandas as pd
from app.config import load_config
from app.indicators import compute_indicators
from app.signal_logic import gated_signal
from app.sources import fetch_binance_klines

cfg = load_config()
limit = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
df = fetch_binance_klines(cfg["symbol"], cfg["interval"], limit).reset_index(drop=True)

trades, i = [], 60
while i < len(df) - 1:
    sig_df = df.iloc[: i + 1]
    ind = compute_indicators(sig_df)
    s, _ = gated_signal(ind, "neutral", cfg)
    if s["signal"] == "WAIT":
        i += 1
        continue
    entry, sl, tp, side = ind["price"], s["stop_loss"], s["take_profit"], s["signal"]
    pnl = None
    for j in range(i + 1, len(df)):
        hi, lo = df.high[j], df.low[j]
        hit_sl = lo <= sl if side == "BUY" else hi >= sl
        hit_tp = hi >= tp if side == "BUY" else lo <= tp
        if hit_sl:  # assume worst case when both hit in one candle
            pnl = (sl - entry) if side == "BUY" else (entry - sl); break
        if hit_tp:
            pnl = (tp - entry) if side == "BUY" else (entry - tp); break
    if pnl is None:
        break
    trades.append(pnl)
    i = j + 1

if not trades:
    print("No trades generated."); sys.exit()
t = pd.Series(trades)
curve = t.cumsum()
dd = (curve.cummax() - curve).max()
gp, gl = t[t > 0].sum(), -t[t < 0].sum()
print(f"Trades: {len(t)}  Win rate: {(t > 0).mean():.1%}  "
      f"Profit factor: {gp / gl if gl else float('inf'):.2f}  "
      f"Net (price pts): {t.sum():.2f}  Max drawdown (pts): {dd:.2f}")
