"""FR-9: API keys and tunables live in config.json, never in code."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Where trades and logs are written. Point MARKORA_DATA_DIR at a persistent volume when hosting (e.g. /data).
DATA_DIR = Path(os.environ.get("MARKORA_DATA_DIR") or ROOT)
try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)      # a hosted container starts without /data
except OSError:                                      # cannot create it (no permission): still run, using the app folder
    DATA_DIR = ROOT

DEFAULTS = {
    "cryptopanic_token": "",
    "coingecko_demo_key": "",
    "symbol": "ETHUSDC",
    "use_backup_feeds": True,   # if Binance rate-limits/blocks this server, read candles from Bybit, then OKX
    "interval": "15m",
    "poll_seconds": 3,   # server-side refresh; the browser gets live ticks from Binance directly
    "news_poll_seconds": 300,
    "stale_after_seconds": 15,
    "sl_atr": 1.5,
    "tp_atr": 2.5,
    "min_score": 2,
    "fast_entry": True,
    "auth_user": "trader",
    "auth_password": "trader123",
    "auth_password_hash": "",   # scrypt hash from tools/hash_password.py; when set, auth_password is ignored
    "totp_secret": "",          # base32 secret from tools/totp_setup.py; when set, login also needs a 6-digit code
    "session_hours": 12,
    "scalp_tp_points": 5,
    "scalp_sl_points": 5,
    "scalp_max_hold_minutes": 5,
    "fee_pct": 0.10,
    "min_confidence": 80,
    "account_size": 1000,
    "risk_pct": 1.0,
    "news_bullish_above": 0.2,
    "news_bearish_below": -0.2,
    "log_file": "signals_log.csv",
    "log_every_cycle": False,
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    path = ROOT / "config.json"
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    # Hosting: environment variables BOT_<KEY> override config.json (e.g. BOT_AUTH_PASSWORD).
    for key, default in DEFAULTS.items():
        raw = os.environ.get("BOT_" + key.upper())
        if raw is not None:
            cfg[key] = (raw.lower() in ("1", "true", "yes") if isinstance(default, bool)
                        else type(default)(raw))
    return cfg
