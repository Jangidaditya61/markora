import asyncio
import os
import hmac
import json
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .engine import Engine
from .security import (HSTS, LoginLimiter, SECURITY_HEADERS, Totp, client_ip, finite_number, safe_json,
                       verify_password)
from .tradecheck import analyze

engine = Engine()
if os.environ.get("SIGNALBOT_ENV") == "production" and not engine.cfg["auth_password_hash"] \
        and engine.cfg["auth_password"] in ("trader123", ""):
    raise SystemExit("Refusing to start in production with the default password. "
                     "Set BOT_AUTH_PASSWORD_HASH (recommended) or BOT_AUTH_PASSWORD.")
TOTP = Totp(engine.cfg["totp_secret"]) if engine.cfg["totp_secret"] else None
STATIC = Path(__file__).parent / "static"
SESSIONS: dict[str, float] = {}  # token -> expiry (in memory; restart = everyone signs in again)
COOKIE = "session"
LIMITER = LoginLimiter()


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(engine.run())
    yield
    task.cancel()


app = FastAPI(title="Markora", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """Always answer with JSON the page can show, never a bare 'Internal Server Error' (which is blank over HTTP/2)."""
    import logging
    import traceback
    # log the error TYPE and where it happened (file:line), never the message: messages can carry URLs/tokens
    where = " <- ".join(f"{Path(f.filename).name}:{f.lineno} in {f.name}" for f in reversed(traceback.extract_tb(exc.__traceback__)[-4:]))
    logging.getLogger("markora").warning("unhandled %s on %s at %s", type(exc).__name__, request.url.path, where)
    what = type(exc).__name__
    if isinstance(exc, OSError) and getattr(exc, "filename", None):      # which file: helps, and a file name is not a secret
        what += f": {Path(str(exc.filename)).name}"
    return JSONResponse({"detail": f"Something went wrong on the server ({what}). Please try again."}, status_code=500)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if request.url.scheme == "https":   # behind Render's proxy, --proxy-headers makes this reflect the real scheme
        response.headers.setdefault("Strict-Transport-Security", HSTS)
    return response


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _authed(request: Request) -> bool:
    exp = SESSIONS.get(request.cookies.get(COOKIE, ""))
    return bool(exp and exp > time.time())


def require_auth(request: Request):
    if not _authed(request):
        raise HTTPException(401, "Not signed in")


FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="12" fill="#0b1020"/>'
           '<path d="M8 33l9-10 7 6 9-13 7 8" fill="none" stroke="#38bdf8" stroke-width="3.5" stroke-linecap="round" '
           'stroke-linejoin="round"/></svg>')


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(FAVICON, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


NO_CACHE = {"Cache-Control": "no-store"}  # always load the latest page, never a stale cached copy


@app.get("/")
def dashboard(request: Request):
    return (FileResponse(STATIC / "index.html", headers=NO_CACHE) if _authed(request)
            else RedirectResponse("/login"))


@app.get("/login")
def login_page(request: Request):
    return RedirectResponse("/") if _authed(request) else FileResponse(STATIC / "login.html", headers=NO_CACHE)


@app.get("/api/login-options")
def login_options():
    return {"totp": TOTP is not None}


@app.get("/api/login-hint")
def login_hint():
    """Pre-fills the login form on a local install. Only while the password is still the default
    and never in production, so a changed or hosted password is never revealed."""
    if os.environ.get("SIGNALBOT_ENV") == "production" or engine.cfg["auth_password_hash"] \
            or engine.cfg["auth_password"] != "trader123":
        return {}
    return {"username": engine.cfg["auth_user"], "password": engine.cfg["auth_password"]}


def _purge_sessions(now: float):
    for tok in [t for t, exp in SESSIONS.items() if exp <= now]:
        SESSIONS.pop(tok, None)


@app.post("/api/login")
async def login(request: Request, response: Response):
    ip = client_ip(request)
    retry, ticket = LIMITER.begin(ip)          # counted BEFORE the password check, so parallel guesses can't slip through
    if retry:
        raise HTTPException(429, f"Too many login attempts. Try again in {max(1, round(retry / 60))} minute(s).",
                            headers={"Retry-After": str(retry)})
    body = await safe_json(request)
    ok_user = hmac.compare_digest(str(body.get("username", "")), str(engine.cfg["auth_user"]))
    stored = engine.cfg["auth_password_hash"] or str(engine.cfg["auth_password"])
    ok_pass = verify_password(str(body.get("password", "")), stored)
    ok_code = TOTP.verify(body.get("code", "")) if TOTP else True   # always evaluated: no hint about which part failed
    if not (ok_user and ok_pass and ok_code):
        await asyncio.sleep(1)  # slow down password guessing
        raise HTTPException(401, "Wrong username, password or code")
    LIMITER.success(ip, ticket)
    now = time.time()
    _purge_sessions(now)
    token = secrets.token_urlsafe(32)
    hours = float(engine.cfg["session_hours"])
    SESSIONS[token] = now + hours * 3600
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", max_age=int(hours * 3600))
    return {"ok": True, "user": engine.cfg["auth_user"]}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    SESSIONS.pop(request.cookies.get(COOKIE, ""), None)
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me", dependencies=[Depends(require_auth)])
def me():
    return {"user": engine.cfg["auth_user"], "symbol": engine.cfg["symbol"]}


@app.get("/api/state", dependencies=[Depends(require_auth)])
def state():
    return engine.state


@app.get("/api/log", dependencies=[Depends(require_auth)])
def log(limit: int = 50):
    return engine.read_log(max(1, min(int(limit), 500)))


@app.get("/api/candles", dependencies=[Depends(require_auth)])
def candles():
    return engine.candles


@app.post("/api/predict", dependencies=[Depends(require_auth)])
def predict():
    """Streams real analysis progress as newline-delimited JSON.
    Only one trade at a time: refused while a paper trade is running (the page closes it first, after you confirm)."""
    if engine.paper.trade:
        raise HTTPException(409, "A paper trade is still running. Close it before predicting the next trade.")
    def gen():
        for ev in engine.predict_steps():
            yield json.dumps(ev) + "\n"
    return StreamingResponse(gen(), media_type="application/x-ndjson")


def _now():
    return int(time.time() * 1000)


@app.get("/api/trade", dependencies=[Depends(require_auth)])
def trade_status():
    return engine.paper.snapshot()


@app.post("/api/trade/open", dependencies=[Depends(require_auth)])
def trade_open(force: bool = False):
    """Open a paper trade from the current plan. If one is running, require force=true (UI asks first)."""
    st = engine.state
    if engine.paper.trade:
        if not force:
            raise HTTPException(409, "A trade is already running")
        engine.paper.close(st["price"], _now(), "Closed to start the next trade")
    try:
        engine.paper.open(st["plan"], st["price"], _now())
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    st["paper"] = engine.paper.snapshot()
    return st["paper"]


@app.post("/api/trade/close", dependencies=[Depends(require_auth)])
def trade_close():
    if not engine.paper.trade:
        raise HTTPException(400, "No trade is running")
    if engine.state["price"] is None:
        raise HTTPException(503, "No live price right now, so the trade cannot be closed yet. Try again in a moment.")
    engine.paper.close(engine.state["price"], _now())
    engine.state["paper"] = engine.paper.snapshot()
    return engine.state["paper"]


def _sigma():
    closes = [c["close"] for c in engine.candles[-97:]]
    diffs = [closes[i + 1] - closes[i] for i in range(len(closes) - 1)]
    if len(diffs) <= 5:
        return None
    mean = sum(diffs) / len(diffs)
    return (sum((d - mean) ** 2 for d in diffs) / len(diffs)) ** 0.5


def _num(b, key, label, optional=False):
    raw = b.get(key)
    if raw in (None, ""):
        if optional:
            return None
        raise ValueError(f"Enter the {label}")
    return finite_number(raw, label)


def _analyze(b, price):
    return analyze(str(b.get("side", "")), _num(b, "entry", "entry price"), _num(b, "target", "exit (target) price"),
                   _num(b, "stop", "stop-loss", optional=True), price,
                   engine.state["indicators"], engine.state["signal"], _sigma())


@app.post("/api/trade-check", dependencies=[Depends(require_auth)])
async def trade_check(request: Request):
    """Stateless what-if: analyse an entry/exit without tracking it."""
    st = engine.state
    if st["price"] is None:
        raise HTTPException(503, "No live price yet")
    try:
        return _analyze(await safe_json(request), st["price"])
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/my-trade")
def my_trade_page(request: Request):
    return (FileResponse(STATIC / "my_trade.html", headers=NO_CACHE) if _authed(request)
            else RedirectResponse("/login"))


@app.get("/api/my/state", dependencies=[Depends(require_auth)])
def my_state():
    """Your tracked trade (max one live), its live hold/close analysis, and your track record."""
    snap = engine.my.snapshot()
    t, st = snap["trade"], engine.state
    analysis = None
    if t and st["price"] is not None:
        try:
            analysis = analyze(t["side"], t["entry"], t["take_profit"], t["stop_loss"], st["price"],
                               st["indicators"], st["signal"], _sigma())
        except ValueError:
            analysis = None
    return {**snap, "price": st["price"], "analysis": analysis,
            "levels": (st["indicators"] or {}).get("levels")}


@app.post("/api/my/open", dependencies=[Depends(require_auth)])
async def my_open(request: Request):
    """Start tracking a trade you took. Only one live trade at a time."""
    st = engine.state
    if st["price"] is None:
        raise HTTPException(503, "No live price yet")
    if engine.my.trade:
        raise HTTPException(409, "You already have a live trade. Close it before adding another.")
    b = await safe_json(request)
    try:
        a = _analyze(b, st["price"])                     # validates side / target / stop
        size = _num(b, "size", "size", optional=True)
        size = 1.0 if size is None else size
        if size <= 0 or size > 100000:
            raise ValueError("Size must be between 0 and 100000")
        at_entry = analyze(a["side"], a["entry"], a["target"], a["stop"], a["entry"],   # as if price == entry
                           st["indicators"], st["signal"], _sigma())
        frozen = {k: at_entry.get(k) for k in ("confidence", "confidence_level", "p_target", "close_confidence",
                                                "close_level", "eta_minutes")}
        frozen["at_ms"] = _now()
        engine.my.open_manual(a["side"], a["entry"], a["target"], a["stop"], size,
                              a.get("confidence", 0), st["price"], _now(), frozen)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    st["my"] = engine.my.snapshot()
    return my_state()


@app.post("/api/my/close", dependencies=[Depends(require_auth)])
async def my_close(request: Request):
    """Close your live trade at the exit price you got (or the live price if left blank)."""
    if not engine.my.trade:
        raise HTTPException(400, "No live trade to close")
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        px = _num(body, "exit_price", "exit price", optional=True)
    except ValueError as e:
        raise HTTPException(400, str(e))
    price = px if px else engine.state["price"]
    if price is None or price <= 0:
        raise HTTPException(400, "Enter the exit price you got. No live price is available right now.")
    engine.my.close(price, _now(), "Closed by you")
    engine.state["my"] = engine.my.snapshot()
    return my_state()