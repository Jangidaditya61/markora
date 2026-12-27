import time

import pytest
from fastapi.testclient import TestClient

from app import main
from app.security import LoginLimiter, Totp, finite_number, hash_password, new_totp_secret, verify_password


@pytest.fixture
def fresh_client():
    main.LIMITER = LoginLimiter()
    main.SESSIONS.clear()
    return TestClient(main.app)


def creds(pw=None):
    return {"username": main.engine.cfg["auth_user"], "password": pw or main.engine.cfg["auth_password"]}


# ---------------- rate limiting
def test_limiter_blocks_after_five_attempts_and_counts_bursts():
    l = LoginLimiter()
    results = [l.begin("9.9.9.9", 1000 + i * 0.001)[0] for i in range(8)]  # a near-simultaneous burst
    assert results[:5] == [0] * 5 and all(r > 0 for r in results[5:])


def test_limiter_other_address_unaffected_and_unblocks_later():
    l = LoginLimiter()
    for i in range(7):
        l.begin("a", 1000 + i)
    assert l.begin("b", 1010)[0] == 0
    assert l.begin("a", 1010 + 901)[0] == 0


def test_limiter_global_bucket_stops_address_rotation():
    l = LoginLimiter(ip_max=5, all_max=20)
    out = [l.begin(f"ip{i}", 1000 + i)[0] for i in range(30)]  # a new address every time
    assert out[:20] == [0] * 20 and all(r > 0 for r in out[20:])


def test_limiter_success_clears_history():
    l = LoginLimiter()
    for i in range(4):
        l.begin("a", 1000 + i)
    _, t = l.begin("a", 1005)
    l.success("a", t)
    assert [l.begin("a", 1006 + i)[0] for i in range(5)] == [0] * 5


def test_login_returns_429_after_repeated_failures(fresh_client, monkeypatch):
    async def nosleep(_): pass
    monkeypatch.setattr(main.asyncio, "sleep", nosleep)
    codes = [fresh_client.post("/api/login", json=creds("wrong")).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    # even the right password is refused while blocked
    r = fresh_client.post("/api/login", json=creds())
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_login_correct_password_still_works_and_cookie_flags(fresh_client):
    r = fresh_client.post("/api/login", json=creds())
    assert r.status_code == 200
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc


def test_spoofed_forwarded_header_does_not_dodge_the_limit(fresh_client, monkeypatch):
    async def nosleep(_): pass
    monkeypatch.setattr(main.asyncio, "sleep", nosleep)
    # attacker prepends fake addresses; the platform appends the real one on the right
    codes = [fresh_client.post("/api/login", json=creds("wrong"),
                               headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"}).status_code for i in range(7)]
    assert codes[5:] == [429, 429]


# ---------------- bad input
@pytest.mark.parametrize("body", ["not json", "[1,2]", "null", '"str"'])
def test_login_bad_body_is_400_not_500(fresh_client, body):
    r = fresh_client.post("/api/login", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_finite_number_rejects_nan_inf_and_huge():
    for bad in ("nan", "inf", "-inf", 1e300, "abc", None):
        with pytest.raises(ValueError):
            finite_number(bad, "value")
    assert finite_number("12.5", "value") == 12.5


# ---------------- sessions
def test_expired_sessions_are_purged_on_login(fresh_client):
    main.SESSIONS["old"] = time.time() - 10
    fresh_client.post("/api/login", json=creds())
    assert "old" not in main.SESSIONS


# ---------------- headers / CSP
def test_security_headers_on_pages_api_and_static(fresh_client):
    for path in ("/login", "/api/me", "/static/theme.js", "/static/vendor/lightweight-charts.js"):
        h = fresh_client.get(path).headers
        assert h["x-content-type-options"] == "nosniff", path
        assert h["x-frame-options"] == "DENY", path
        assert "frame-ancestors 'none'" in h["content-security-policy"], path
        assert "script-src 'self'" in h["content-security-policy"] and "'unsafe-inline'" not in h["content-security-policy"].split("style-src")[0], path
        assert "strict-transport-security" not in h  # plain http: no HSTS


def test_hsts_only_over_https():
    c = TestClient(main.app, base_url="https://testserver")
    assert "max-age=" in c.get("/login").headers["strict-transport-security"]


def test_pages_have_no_inline_scripts_or_third_party_script_hosts():
    import re
    from pathlib import Path
    for name in ("index.html", "my_trade.html", "login.html"):
        html = (Path(main.STATIC) / name).read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), name       # no inline <script>
        assert not re.search(r"\son[a-z]+\s*=", html), name                    # no onclick= style handlers
        assert "unpkg.com" not in html and "http://" not in html, name


# ---------------- hardening
def _login(c):
    assert c.post("/api/login", json=creds()).status_code == 200


def test_api_docs_are_not_public(fresh_client):
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert fresh_client.get(p).status_code in (404, 401, 307), p
    assert fresh_client.get("/openapi.json").status_code != 200


@pytest.mark.parametrize("bad", ["nan", "NaN", "inf", "-inf", 1e300, "abc"])
def test_trade_check_rejects_bad_numbers_with_400(fresh_client, bad):
    _login(fresh_client)
    main.engine.state["price"] = main.engine.state["price"] or 1500.0
    r = fresh_client.post("/api/trade-check", json={"side": "LONG", "entry": bad, "target": 1510, "stop": 1490})
    assert r.status_code == 400
    assert "Traceback" not in r.text and "cannot convert" not in r.text


def test_trade_check_malformed_json_is_400(fresh_client):
    _login(fresh_client)
    main.engine.state["price"] = main.engine.state["price"] or 1500.0
    r = fresh_client.post("/api/trade-check", content="{oops", headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_log_limit_is_clamped(fresh_client):
    _login(fresh_client)
    assert fresh_client.get("/api/log?limit=99999999").status_code == 200
    assert fresh_client.get("/api/log?limit=-5").status_code == 200


def test_news_error_text_never_leaks_exception_details():
    import inspect
    from app import engine
    src = inspect.getsource(engine)
    assert "error=str(e)" not in src and '"detail": str(e)' not in src


def test_front_end_escapes_headlines_and_checks_urls():
    from pathlib import Path
    js = (Path(main.STATIC) / "index.js").read_text(encoding="utf-8")
    assert "esc(h.title)" in js and "safeUrl(h.url)" in js
    assert "${h.title}" not in js and "${h.url}" not in js


# ---------------- password hash + MFA login
def test_login_with_password_hash(fresh_client, monkeypatch):
    monkeypatch.setitem(main.engine.cfg, "auth_password_hash", hash_password("a-Very-Long-pass-123"))
    assert fresh_client.post("/api/login", json=creds("trader123")).status_code in (401, 429)
    main.LIMITER = LoginLimiter()
    assert fresh_client.post("/api/login", json=creds("a-Very-Long-pass-123")).status_code == 200


def test_login_hint_hidden_when_hash_set(fresh_client, monkeypatch):
    monkeypatch.setitem(main.engine.cfg, "auth_password_hash", hash_password("x" * 14))
    assert fresh_client.get("/api/login-hint").json() == {}


def test_totp_login_needs_valid_code_and_code_is_single_use(fresh_client, monkeypatch):
    from app.security import _hotp
    secret = new_totp_secret()
    monkeypatch.setattr(main, "TOTP", Totp(secret))
    assert fresh_client.get("/api/login-options").json() == {"totp": True}
    body = creds()
    assert fresh_client.post("/api/login", json=body).status_code == 401               # no code
    assert fresh_client.post("/api/login", json={**body, "code": "000000"}).status_code == 401
    code = _hotp(secret, int(time.time() // 30))
    assert fresh_client.post("/api/login", json={**body, "code": code}).status_code == 200
    assert fresh_client.post("/api/login", json={**body, "code": code}).status_code == 401  # replay refused


def test_no_totp_by_default(fresh_client, monkeypatch):
    monkeypatch.setattr(main, "TOTP", None)
    assert fresh_client.get("/api/login-options").json() == {"totp": False}
