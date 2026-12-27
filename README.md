# Markora

Markora is a signal and paper-trading dashboard for global markets. It currently runs on ETHUSDC futures (Binance); more markets are planned. Paper trading only: it never places real orders.

FastAPI backend + mobile-friendly dashboard. Binance 15m candles every 5 s -> BUY/SELL/WAIT with SL/TP,
CryptoPanic news filter, Fear & Greed warning, CSV log, CoinGecko price fallback.

## Run
    pip install -r requirements.txt
    # put your keys in config.json (copy of config.example.json)
    uvicorn app.main:app --host 0.0.0.0 --port 8000
Open http://localhost:8000 (on your phone: http://<pc-ip>:8000 on the same Wi-Fi).

## Other
    pytest                  # signal-rule tests
    python backtest.py      # Phase 3 backtest on past candles
API: `/api/state`, `/api/log`. Log: `signals_log.csv` (BUY/SELL changes; set `log_every_cycle` for all).

Data credits: Binance, CryptoPanic (news), Alternative.me (Fear & Greed), CoinGecko (backup price).

## Deploy (Render)
1. Push this repo to GitHub (private is fine).
2. On https://render.com choose New > Blueprint, pick the repo; it reads `render.yaml`.
3. Set `BOT_AUTH_PASSWORD` (required; the app refuses to start in production with the default one),
   and optionally `BOT_CRYPTOPANIC_TOKEN` / `BOT_COINGECKO_DEMO_KEY`.
4. Open the `https://...onrender.com` link it gives you.

Notes: the region is Frankfurt because Binance Futures blocks US IPs. The free plan sleeps after ~15 min
without visits and its disk is wiped on restart (paper-trade logs are lost); use a paid plan or a small VPS
for always-on. Any `BOT_<SETTING>` environment variable overrides `config.json`.

## Security notes

- **Login:** at most 5 wrong guesses per address per 15 minutes (20 across all addresses), then it locks for a while.
- **Password hash (recommended for hosting):** run `python tools/hash_password.py`, set `BOT_AUTH_PASSWORD_HASH` on your host and delete `BOT_AUTH_PASSWORD`.
- **Two-step login (optional):** run `python tools/totp_setup.py`, add the key to an authenticator app and set `BOT_TOTP_SECRET` on your host.
- **Headers:** strict Content-Security-Policy (no inline scripts, chart library served from this app), `X-Frame-Options: DENY`, `nosniff`, and HSTS over HTTPS.
- **Dependencies:** pinned in `requirements.txt` (run `pip install -r requirements-dev.txt` for tests). Re-check with `pip-audit -r requirements.txt` now and then.
- Sessions live in memory, so every restart signs everyone out. The app places no real orders and holds no exchange keys.
