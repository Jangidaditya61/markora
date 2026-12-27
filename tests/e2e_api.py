"""Live end-to-end API tester (not part of pytest). Start two servers, then run:
    python tests/e2e_api.py 50 http://127.0.0.1:8101 http://127.0.0.1:8102
It runs N full flows against variant A and variant B and prints pass/fail and latency for each.
Use throwaway copies of the app: it opens and closes trades."""
import json, statistics, sys, time
import requests

N = int(sys.argv[1]) if len(sys.argv) > 1 else 50
VARIANTS = {"A": sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8101",
            "B": sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8102"}
results = {v: {"checks": {}, "lat": {}, "plans": [], "trades": [], "errors": []} for v in VARIANTS}


def run(v, base, i):
    R = results[v]
    s = requests.Session()

    def chk(name, ok, detail=""):
        c = R["checks"].setdefault(name, [0, 0])
        c[0 if ok else 1] += 1
        if not ok:
            R["errors"].append(f"[{v}#{i}] {name}: {detail}")

    def call(method, path, **kw):
        t = time.perf_counter()
        r = s.request(method, base + path, timeout=30, allow_redirects=False, **kw)
        R["lat"].setdefault(path.split("?")[0], []).append((time.perf_counter() - t) * 1000)
        return r

    # --- auth ---
    chk("page / redirects to login when signed out", call("GET", "/").status_code in (302, 303, 307), "")
    chk("page /my-trade redirects when signed out", call("GET", "/my-trade").status_code in (302, 303, 307))
    chk("protected API 401 when signed out", call("GET", "/api/state").status_code == 401)
    chk("login page loads", call("GET", "/login").status_code == 200)
    chk("login hint endpoint", call("GET", "/api/login-hint").status_code == 200)
    chk("API docs are not public", call("GET", "/openapi.json").status_code != 200)
    h = call("GET", "/login").headers
    chk("security headers present", "frame-ancestors" in h.get("content-security-policy", "") and h.get("x-content-type-options") == "nosniff")
    if i % 10 == 0:   # the login limiter allows only a few wrong guesses per 15 minutes, so do this only now and then
        chk("wrong password rejected", call("POST", "/api/login", json={"username": "trader", "password": "nope"}).status_code == 401)
    r = call("POST", "/api/login", json={"username": "trader", "password": "trader123"})
    chk("login succeeds", r.status_code == 200 and r.json().get("ok"), r.text[:80])
    chk("session cookie is HttpOnly", "httponly" in r.headers.get("set-cookie", "").lower())
    chk("/api/me", call("GET", "/api/me").json().get("user") == "trader")
    r = call("GET", "/")
    chk("dashboard page 200 + no-store + has Markora nav", r.status_code == 200 and "no-store" in r.headers.get("cache-control", "") and "Markora" in r.text and "/my-trade" in r.text)
    r = call("GET", "/my-trade")
    chk("my-trade page 200", r.status_code == 200 and "Markora" in r.text)
    chk("theme.js + pro.css served", call("GET", "/static/theme.js").status_code == 200 and call("GET", "/static/pro.css").status_code == 200)

    # --- data ---
    st = call("GET", "/api/state").json()
    chk("state has price/indicators/signal/plan keys", all(k in st for k in ("price", "indicators", "signal", "plan", "news", "fear_greed")), str(list(st)))
    chk("state price is a number", isinstance(st.get("price"), (int, float)))
    ind = st.get("indicators") or {}
    chk("indicators sane (RSI 0-100, ATR>0)", 0 <= ind.get("rsi", -1) <= 100 and ind.get("atr", 0) > 0, str(ind)[:100])
    lv = ind.get("levels") or {}
    sup, res = lv.get("supports", []), lv.get("resistances", [])
    chk("S/R levels present", bool(sup) and bool(res), str(lv)[:120])
    chk("supports below price, resistances above", all(x["price"] < st["price"] for x in sup) and all(x["price"] > st["price"] for x in res))
    chk("levels sorted nearest first", [abs(x["dist"]) for x in sup] == sorted(abs(x["dist"]) for x in sup) and [x["dist"] for x in res] == sorted(x["dist"] for x in res))
    chk("level fields (strength 1-3, touches, zone)", all(1 <= x["strength"] <= 3 and "touches" in x and len(x["zone"]) == 2 for x in sup + res))
    cj = call("GET", "/api/candles").json()
    cs = cj if isinstance(cj, list) else cj.get("candles", [])
    chk("candles returned (>=50)", len(cs) >= 50, str(len(cs)))
    chk("log endpoint", call("GET", "/api/log?limit=5").status_code == 200)

    # --- Next Trade: streaming analysis ---
    t = time.perf_counter()
    r = call("POST", "/api/predict", stream=True)
    steps, final = [], None
    for line in r.iter_lines():
        if line:
            m = json.loads(line)
            steps.append(m)
            final = m
    R["lat"].setdefault("predict(total)", []).append((time.perf_counter() - t) * 1000)
    chk("predict streams multiple steps", len(steps) >= 4, str(len(steps)))
    chk("predict ends with a plan/result", final is not None and ("plan" in final or final.get("done") or final.get("type") == "result"), str(final)[:120])
    plan = st.get("plan")
    R["plans"].append({"action": (plan or {}).get("action") if isinstance(plan, dict) else None,
                       "conf": (plan or {}).get("confidence") if isinstance(plan, dict) else None,
                       "rr": (plan or {}).get("rr") if isinstance(plan, dict) else None})

    # --- paper trading ---
    call("POST", "/api/trade/close")  # clean slate
    r = call("POST", "/api/trade/open")
    opened = r.status_code == 200
    chk("paper open returns 200 or a clean 400 (no active plan)", r.status_code in (200, 400), f"{r.status_code} {r.text[:100]}")
    if opened:
        tr = r.json().get("trade") or {}
        chk("paper trade has entry/SL/TP on the right sides",
            (tr["side"] == "LONG" and tr["stop_loss"] < tr["entry"] < tr["take_profit"]) or
            (tr["side"] == "SHORT" and tr["take_profit"] < tr["entry"] < tr["stop_loss"]), str(tr)[:160])
        chk("second open without force -> 409", call("POST", "/api/trade/open").status_code == 409)
        chk("predict refused (409) while a paper trade runs", call("POST", "/api/predict").status_code == 409)
        chk("trade status shows running", bool(call("GET", "/api/trade").json().get("trade")))
        r2 = call("POST", "/api/trade/open?force=true")
        chk("force open closes current and starts next", r2.status_code in (200, 400), r2.text[:100])
        rc = call("POST", "/api/trade/close")
        chk("close paper trade", rc.status_code in (200, 400), rc.text[:100])
        snap = call("GET", "/api/trade").json()
        chk("no trade running after close", not snap.get("trade"))
        R["trades"].append(snap.get("stats", {}).get("trades"))
    chk("close with nothing running -> 400", call("POST", "/api/trade/close").status_code == 400)

    # --- trade-check (stateless) ---
    px = st["price"]
    ok = call("POST", "/api/trade-check", json={"side": "LONG", "entry": px, "target": px + 5, "stop": px - 5})
    chk("trade-check valid LONG", ok.status_code == 200 and "verdict" in ok.json() and "close_confidence" in ok.json(), ok.text[:100])
    chk("trade-check valid SHORT", call("POST", "/api/trade-check", json={"side": "SHORT", "entry": px, "target": px - 5, "stop": px + 5}).status_code == 200)
    chk("trade-check LONG with target below entry -> 400", call("POST", "/api/trade-check", json={"side": "LONG", "entry": px, "target": px - 5, "stop": px - 9}).status_code == 400)
    chk("trade-check stop on wrong side -> 400", call("POST", "/api/trade-check", json={"side": "LONG", "entry": px, "target": px + 5, "stop": px + 2}).status_code == 400)
    chk("trade-check bad side -> 400", call("POST", "/api/trade-check", json={"side": "UP", "entry": px, "target": px + 5}).status_code == 400)
    chk("trade-check missing entry -> 400", call("POST", "/api/trade-check", json={"side": "LONG", "target": px + 5}).status_code == 400)
    chk("trade-check non-numeric -> 400", call("POST", "/api/trade-check", json={"side": "LONG", "entry": "abc", "target": 5}).status_code == 400)
    chk("trade-check default stop 1:1", call("POST", "/api/trade-check", json={"side": "LONG", "entry": px, "target": px + 4}).json().get("stop") == px - 4)

    # --- My Trade (one live at a time) ---
    call("POST", "/api/my/close")
    chk("my/open size 0 -> 400", call("POST", "/api/my/open", json={"side": "LONG", "entry": px, "target": px + 5, "stop": px - 5, "size": 0}).status_code == 400)
    chk("my/open bad levels -> 400", call("POST", "/api/my/open", json={"side": "LONG", "entry": px, "target": px - 1}).status_code == 400)
    r = call("POST", "/api/my/open", json={"side": "LONG" if i % 2 == 0 else "SHORT", "entry": px,
                                          "target": px + (5 if i % 2 == 0 else -5), "stop": px - (5 if i % 2 == 0 else -5), "size": 2})
    chk("my/open valid", r.status_code == 200, r.text[:120])
    if r.status_code == 200:
        d = r.json()
        tr = d.get("trade") or {}
        e = tr.get("entry_check") or {}
        chk("my/state returns levels + S/R notes", bool(call("GET", "/api/my/state").json().get("levels")) and
            any("esistance" in n or "upport" in n or "level" in n for n in (call("GET", "/api/my/state").json().get("analysis") or {}).get("notes", [])), "")
        chk("entry_check frozen values saved", all(k in e for k in ("confidence", "p_target", "close_confidence")), str(e))
        chk("my/open second -> 409 (one live trade only)", call("POST", "/api/my/open", json={"side": "LONG", "entry": px, "target": px + 5}).status_code == 409)
        time.sleep(1.2)
        d2 = call("GET", "/api/my/state").json()
        e2 = (d2.get("trade") or {}).get("entry_check") or {}
        chk("entry values do NOT change during trade", e2 == e, f"{e} vs {e2}")
        a = d2.get("analysis") or {}
        chk("live analysis has confidence + close_confidence", "confidence" in a and 0 <= a.get("close_confidence", -1) <= 100, str(a)[:100])
        rc = call("POST", "/api/my/close", json={})
        chk("my/close", rc.status_code == 200 and not rc.json().get("trade"), rc.text[:100])
        hist = rc.json().get("history") or []
        chk("closed trade recorded in history", len(hist) >= 1 and hist[0].get("reason"), str(hist[:1])[:100])
    chk("my/close with none -> 400", call("POST", "/api/my/close", json={}).status_code == 400)

    # --- logout ---
    chk("favicon served", call("GET", "/favicon.ico").status_code == 200)
    chk("logout", call("POST", "/api/logout").status_code == 200)
    chk("after logout API is 401", call("GET", "/api/state").status_code == 401)


for i in range(1, N + 1):
    for v, base in VARIANTS.items():
        try:
            run(v, base, i)
        except Exception as ex:  # a crash is a failure
            results[v]["errors"].append(f"[{v}#{i}] CRASH {type(ex).__name__}: {ex}")
            results[v]["checks"].setdefault("run completed without crash", [0, 0])[1] += 1
        else:
            results[v]["checks"].setdefault("run completed without crash", [0, 0])[0] += 1

json.dump(results, open("e2e_results.json", "w"))
print("RUNS", N)
for v in VARIANTS:
    R = results[v]
    p = sum(c[0] for c in R["checks"].values()); f = sum(c[1] for c in R["checks"].values())
    print(f"\n=== Variant {v}: {p} passed, {f} failed ({p + f} checks)")
    for n, (a, b) in R["checks"].items():
        if b:
            print(f"  FAIL x{b}/{a + b}: {n}")
    for e in R["errors"][:8]:
        print("   ", e)
    print("  latency ms (median / p95):")
    for path, xs in sorted(R["lat"].items()):
        xs = sorted(xs)
        print(f"    {path:22s} {statistics.median(xs):8.0f} / {xs[int(len(xs) * .95) - 1]:8.0f}")
