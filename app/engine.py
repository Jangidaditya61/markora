"""One background loop; each source is called at its own pace."""
import asyncio
import requests
import csv
import logging
import time
from datetime import datetime, timezone

from .config import DATA_DIR, load_config
from .indicators import candle_series, compute_indicators
from .signal_logic import gated_signal, news_label
from .paper import PaperTrader
from .plan import build_plan
from . import sources

log = logging.getLogger("markora")   # log error TYPES only: exception text can contain URLs with API tokens

LOG_FIELDS = ["time", "price", "ema7", "ema25", "macd_hist", "rsi", "atr", "volume",
              "volume_avg10", "news_score", "news_label", "score", "signal",
              "stop_loss", "take_profit", "reason"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _Paused(Exception):
    """We are deliberately not calling Binance for a while after a rate limit / ban."""

    def __init__(self, seconds: float):
        super().__init__(f"paused {int(seconds)}s")
        self.seconds = seconds


def explain_error(e: Exception) -> str:
    """A safe, specific reason for the screen: only an HTTP status or the error type, never the URL or its query
    string (a news URL carries an API token)."""
    if isinstance(e, (requests.Timeout, requests.ConnectionError)):
        return "Binance is not reachable right now (tried 3 times). Check your internet and try again."
    if isinstance(e, _Paused):
        return (f"Binance has limited this server's requests. The bot is waiting about {max(1, round(e.seconds / 60))} "
                "minute(s) and will reconnect by itself.")
    if isinstance(e, requests.HTTPError) and getattr(e, "response", None) is not None:
        code = e.response.status_code
        if code == 418:
            return ("Binance has temporarily blocked this server's address (HTTP 418) after too many requests. "
                    "It clears by itself; the bot is backing off and will reconnect.")
        if code == 429:
            return "Binance is rate-limiting this server (HTTP 429). The bot is backing off and will reconnect."
        if code in (403, 451):
            return (f"Binance is blocking this server's location (HTTP {code}). "
                    "Host the app in a region Binance allows, such as Frankfurt or Singapore.")
        if code >= 500:
            return f"Binance had a server error (HTTP {code}). Try again in a moment."
        return f"Binance rejected the request (HTTP {code})."
    if isinstance(e, ValueError):
        return "Binance sent an answer the bot could not read. Try again."
    if isinstance(e, requests.RequestException):
        return f"Network problem talking to Binance ({type(e).__name__}). Try again."
    return f"Analysis failed ({type(e).__name__}). Try again."


class Engine:
    def __init__(self):
        self.cfg = load_config()
        self.state = {
            "symbol": self.cfg["symbol"], "price": None, "price_source": None,
            "timestamp": None, "stale": True, "indicators": None, "indicators_paused": False,
            "signal": None, "news": {"score": None, "label": "neutral", "headlines": [],
                                     "error": None, "updated": None},
            "fear_greed": None, "errors": [], "outlook": None, "plan": None, "paper": None, "my": None,
        }
        self.candles = []
        self._last_price_ts = 0.0
        self._last_logged = None
        self._news_at = 0.0
        self._fng_at = 0.0
        self._blocked_until = 0.0   # no Binance calls before this time (after a 429/418)
        self._backoff_n = 0
        self.paper = PaperTrader(DATA_DIR, self.cfg["fee_pct"])
        self.my = PaperTrader(DATA_DIR, self.cfg["fee_pct"], "my_trades_log.csv", "my_trade.json")
        self.log_path = DATA_DIR / self.cfg["log_file"]

    # ---- cycle pieces (blocking calls run in a thread) ----
    def _note_block(self, e: Exception):
        """After a 429/418 stay away from Binance: for as long as it asked, and at least 1, 2, 4... minutes (max 15)."""
        if not isinstance(e, sources.RateLimited):
            return
        wait = max(e.retry_after, min(900.0, 60.0 * 2 ** self._backoff_n))
        self._backoff_n += 1
        self._blocked_until = time.time() + wait
        log.warning("binance rate limit HTTP %s: pausing %ds", e.status, int(wait))

    def _load_candles(self):
        """Candles from Binance; if Binance is paused, rate-limiting us or unreachable, from a backup exchange.
        Returns (DataFrame, source name). Raises the Binance error if every source fails."""
        sym, iv = self.cfg["symbol"], self.cfg["interval"]
        first_error = None
        try:
            self._check_not_blocked()
            df = sources.fetch_binance_klines(sym, iv)
            self._backoff_n = 0
            return df, "Binance Futures"
        except Exception as e:
            self._note_block(e)
            first_error = e
        if self.cfg.get("use_backup_feeds", True):
            alt = sources.backup_symbol(sym)
            for name, fn in (("Bybit (backup)", sources.fetch_bybit_klines), ("OKX (backup)", sources.fetch_okx_klines)):
                try:
                    return fn(alt, iv), name
                except Exception as e2:
                    log.warning("backup feed %s failed: %s", name, type(e2).__name__)
        raise first_error

    def _check_not_blocked(self):
        left = self._blocked_until - time.time()
        if left > 0:
            raise _Paused(left)

    def _price_cycle(self):
        errors = []
        try:
            df, src = self._load_candles()
            ind = compute_indicators(df)
            sig, out = gated_signal(ind, self.state["news"]["label"], self.cfg)
            self.state.update(price=ind["price"], price_source=src,
                              indicators=ind, indicators_paused=False, signal=sig)
            self.state["outlook"] = out
            self.state["plan"] = build_plan(ind, sig, self.state["outlook"], self.cfg)
            self.candles = candle_series(df)
            self._last_price_ts = time.time()
            self._log(ind, sig)
        except Exception as e:  # FR / reliability: fall back to CoinGecko, price only
            self._note_block(e)
            errors.append(f"Binance: {explain_error(e)}")   # never the raw error: it contains the request URL
            try:
                price = sources.fetch_coingecko_price(self.cfg["coingecko_demo_key"])
                self.state.update(price=price, price_source="CoinGecko",
                                  indicators_paused=True, signal=None, outlook=None, plan=None)
                self._last_price_ts = time.time()
            except Exception as e2:
                errors.append(f"CoinGecko: {e2}")
        if self.state["price"] is not None and time.time() - self._last_price_ts < 30:
            self.paper.update(self.state["price"], int(time.time() * 1000))
            self.my.update(self.state["price"], int(time.time() * 1000))
        self.state["paper"] = self.paper.snapshot()
        self.state["my"] = self.my.snapshot()
        self.state["errors"] = errors
        self.state["timestamp"] = now_iso()
        self.state["stale"] = (time.time() - self._last_price_ts) > self.cfg["stale_after_seconds"]

    def _news_cycle(self):
        n = self.state["news"]
        try:
            res = sources.fetch_cryptopanic_sentiment(self.cfg["cryptopanic_token"])
            n.update(score=res["score"], headlines=res["headlines"], error=None,
                     label=news_label(res["score"], self.cfg["news_bullish_above"],
                                      self.cfg["news_bearish_below"]))
        except Exception as e:
            log.warning("news fetch failed: %s", type(e).__name__)
            n.update(error="News source unavailable", label="neutral", score=None)
        n["updated"] = now_iso()

    def _fng_cycle(self):
        try:
            self.state["fear_greed"] = sources.fetch_fear_greed()
        except Exception as e:
            self.state["fear_greed"] = {"value": None, "label": f"unavailable ({e})"}

    def _log(self, ind, sig):
        key = (sig["signal"], round(ind["price"], 2) if self.cfg["log_every_cycle"] else None)
        if not self.cfg["log_every_cycle"] and (sig["signal"] == "WAIT" or key == self._last_logged):
            return
        self._last_logged = key
        n = self.state["news"]
        row = {"time": now_iso(), **{k: round(ind[k], 4) for k in
               ("price", "ema7", "ema25", "macd_hist", "rsi", "atr", "volume", "volume_avg10")},
               "news_score": n["score"], "news_label": n["label"], "score": sig["score"],
               "signal": sig["signal"], "stop_loss": sig["stop_loss"],
               "take_profit": sig["take_profit"], "reason": sig["reason"]}
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.log_path.exists()
        with self.log_path.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)

    def predict_steps(self):
        """Run a fresh analysis, yielding progress events (real work, step by step)."""
        def step(id_, label):
            return {"id": id_, "label": label, "status": "start"}
        t0 = time.time()
        try:
            yield step("candles", "Fetching 15m candles from Binance")
            t = time.time()
            df, src = self._load_candles()    # Binance first; backup exchange if Binance is limiting us
            yield {"id": "candles", "status": "done", "ms": round((time.time() - t) * 1000),
                   "detail": f"{len(df)} candles from {src}, last close {df['close'].iloc[-1]:.2f}"}

            yield step("indicators", "Computing EMA, MACD, RSI, ATR")
            t = time.time()
            ind = compute_indicators(df)
            yield {"id": "indicators", "status": "done", "ms": round((time.time() - t) * 1000),
                   "detail": f"EMA7 {ind['ema7']:.2f} | EMA25 {ind['ema25']:.2f} | RSI {ind['rsi']:.1f} | ATR {ind['atr']:.2f}"}

            yield step("context", "Reading news sentiment and market mood")
            news = self.state["news"]["label"]
            fg = self.state.get("fear_greed") or {}
            yield {"id": "context", "status": "done", "ms": 0,
                   "detail": f"News {news} | Fear & Greed {fg.get('value', 'n/a')}"}

            yield step("score", "Scoring trend votes, volume and confidence")
            t = time.time()
            sig, out = gated_signal(ind, news, self.cfg)
            yield {"id": "score", "status": "done", "ms": round((time.time() - t) * 1000),
                   "detail": f"Votes {sig['score']:+d}/4 | volume {'OK' if sig['volume_ok'] else 'low'} | confidence {out['strength']}%"}

            yield step("plan", "Building the trade plan")
            t = time.time()
            plan = build_plan(ind, sig, out, self.cfg)
            self.state.update(price=ind["price"], price_source=src, indicators=ind,
                              indicators_paused=False, signal=sig, outlook=out, plan=plan)
            self.candles = candle_series(df)
            self._last_price_ts = time.time()
            detail = (f"{plan['action']} @ {plan['entry']:.2f}" if plan["action"] != "NO TRADE"
                      else plan.get("note", "No trade"))
            yield {"id": "plan", "status": "done", "ms": round((time.time() - t) * 1000), "detail": detail}
            yield {"id": "result", "status": "done", "plan": plan, "signal": sig,
                   "total_ms": round((time.time() - t0) * 1000)}
        except Exception as e:
            self._note_block(e)
            code = getattr(getattr(e, "response", None), "status_code", None)
            log.warning("analysis failed: %s%s", type(e).__name__, f" (HTTP {code})" if code else "")
            yield {"id": "error", "status": "error", "detail": explain_error(e)}

    def read_log(self, limit: int = 50) -> list[dict]:
        if not self.log_path.exists():
            return []
        with self.log_path.open(encoding="utf-8") as f:
            return list(csv.DictReader(f))[-limit:][::-1]

    async def run(self):
        while True:
            t = time.time()
            if t - self._fng_at > 86400:
                self._fng_at = t
                await asyncio.to_thread(self._fng_cycle)
            if t - self._news_at > self.cfg["news_poll_seconds"]:
                self._news_at = t
                await asyncio.to_thread(self._news_cycle)
            await asyncio.to_thread(self._price_cycle)
            await asyncio.sleep(max(0.5, self.cfg["poll_seconds"] - (time.time() - t)))
