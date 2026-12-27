"""Technical indicators: EMA(7), EMA(25), MACD, RSI(6), ATR(14), volume average."""
import pandas as pd

from .levels import find_levels


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(close: pd.Series, n: int = 6) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    out = 100 - 100 / (1 + rs)
    # no losses at all -> RSI 100
    return out.where(~((loss == 0) & (gain > 0)), 100.0)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def compute_indicators(df: pd.DataFrame) -> dict:
    """df columns: open, high, low, close, volume (oldest first, last row = live candle)."""
    close = df["close"]
    macd_line = ema(close, 12) - ema(close, 26)
    hist = macd_line - ema(macd_line, 9)
    r = rsi(close, 6)
    atr_v = float(atr(df, 14).iloc[-1])
    px = float(close.iloc[-1])
    levels = find_levels(df, atr_v, px)
    return {
        "price": px,
        "ema7": float(ema(close, 7).iloc[-1]),
        "ema25": float(ema(close, 25).iloc[-1]),
        "macd_hist": float(hist.iloc[-1]),
        "rsi": float(r.iloc[-1]),
        "rsi_prev": float(r.iloc[-2]),
        "atr": atr_v,
        # Volume check uses the last CLOSED candle vs the 10 closed candles before it,
        # because the live candle's volume is only partial.
        "volume": float(df["volume"].iloc[-2]),
        "volume_avg10": float(df["volume"].iloc[-12:-2].mean()),
        # nearest swing zones; fall back to the 20-candle low/high if none is found on that side
        "support": (levels["supports"][0]["price"] if levels["supports"] else float(df["low"].iloc[-21:-1].min())),
        "resistance": (levels["resistances"][0]["price"] if levels["resistances"]
                       else float(df["high"].iloc[-21:-1].max())),
        "levels": levels,
        "candle_open_ms": int(df["open_time"].iloc[-1]),
    }


def candle_series(df: pd.DataFrame, n: int = 120) -> list[dict]:
    e7, e25 = ema(df["close"], 7), ema(df["close"], 25)
    out = df.assign(ema7=e7, ema25=e25).tail(n)
    return [{"time": int(r.open_time // 1000), "open": r.open, "high": r.high, "low": r.low,
             "close": r.close, "ema7": r.ema7, "ema25": r.ema25} for r in out.itertuples()]
