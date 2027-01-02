"""Paper trader: opens, tracks and auto-closes SIMULATED trades. Never sends real orders."""
import csv
import json
import threading
import time
import uuid
from pathlib import Path

FIELDS = ["id", "side", "created", "opened", "closed", "entry", "exit", "stop_loss", "take_profit",
          "size", "confidence", "reason", "pnl_pct", "pnl_usd"]


def _iso(ms):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ms / 1000))


class PaperTrader:
    def __init__(self, root: Path, fee_pct: float = 0.10,
                 log_name: str = "trades_log.csv", state_name: str = "open_trade.json"):
        self.fee_pct = fee_pct
        self.log = root / log_name
        self.state_file = root / "data" / state_name
        self.lock = threading.RLock()
        self.trade = None
        if self.state_file.exists():
            self.trade = json.loads(self.state_file.read_text(encoding="utf-8")) or None

    def _save(self):
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(self.trade), encoding="utf-8")

    def _pnl(self, t, price):
        side = 1 if t["side"] == "LONG" else -1
        raw = side * (price - t["entry"])
        usd = raw * t["size"] - self.fee_pct / 100 * t["entry"] * t["size"]
        return round(raw / t["entry"] * 100 - self.fee_pct, 3), round(usd, 2)

    def open(self, plan: dict, price: float, now_ms: int):
        """Start a trade from a plan. Fills at once if the entry is already reachable, else waits (PENDING)."""
        with self.lock:
            if self.trade:
                raise RuntimeError("A trade is already running")
            if not plan or plan.get("action") == "NO TRADE":
                raise ValueError("There is no valid trade plan right now")
            hold_ms = plan["exit_by_ms"] - plan["enter_at_ms"]
            entry, sl, tp = plan["entry"], plan["stop_loss"], plan["exit_tp"]
            if plan.get("active"):  # market entry: fill at the live price, keep the same SL/TP distances
                shift = price - entry
                entry, sl, tp = price, sl + shift, tp + shift
            t = {"id": uuid.uuid4().hex[:8], "side": "LONG" if plan["action"].startswith("BUY") else "SHORT",
                 "status": "PENDING", "created_ms": now_ms, "opened_ms": None,
                 "entry": entry, "stop_loss": sl, "take_profit": tp,
                 "size": plan["position_size"], "confidence": plan["confidence"],
                 "hold_ms": hold_ms, "exit_by_ms": max(plan["exit_by_ms"], now_ms + hold_ms),
                 "last_price": price, "pnl_pct": 0.0, "pnl_usd": 0.0}
            self.trade = t
            self.update(price, now_ms)
            self._save()
            return self.trade

    def open_manual(self, side: str, entry: float, target: float, stop: float, size: float,
                    confidence: int, price: float, now_ms: int, entry_check: dict | None = None):
        """Track a trade the user took themselves: already OPEN at their entry, no time-stop."""
        with self.lock:
            if self.trade:
                raise RuntimeError("A trade is already live. Close it before adding another.")
            self.trade = {"id": uuid.uuid4().hex[:8], "side": side, "status": "OPEN",
                          "created_ms": now_ms, "opened_ms": now_ms, "entry": entry,
                          "stop_loss": stop, "take_profit": target, "size": size,
                          "confidence": confidence, "hold_ms": None, "exit_by_ms": 10 ** 15,
                          "last_price": price, "pnl_pct": 0.0, "pnl_usd": 0.0,
                          "entry_check": entry_check}  # frozen at start, never updated
            self.update(price, now_ms)
            self._save()
            return self.trade

    def update(self, price: float, now_ms: int):
        with self.lock:
            t = self.trade
            if not t:
                return None
            t["last_price"] = price
            long = t["side"] == "LONG"
            if t["status"] == "PENDING":
                if now_ms > t["exit_by_ms"]:
                    return self._finish(price, now_ms, "Cancelled: entry not reached in time", cancelled=True)
                if (price <= t["entry"]) if long else (price >= t["entry"]):
                    t["status"], t["opened_ms"] = "OPEN", now_ms
                    t["exit_by_ms"] = now_ms + t["hold_ms"]
                else:
                    return None
            t["pnl_pct"], t["pnl_usd"] = self._pnl(t, price)
            hit_tp = price >= t["take_profit"] if long else price <= t["take_profit"]
            hit_sl = price <= t["stop_loss"] if long else price >= t["stop_loss"]
            if hit_sl:
                return self._finish(price, now_ms, "Stop-loss hit")
            if hit_tp:
                return self._finish(price, now_ms, "Take-profit hit")
            if now_ms >= t["exit_by_ms"]:
                return self._finish(price, now_ms, "Time-stop reached")
            self._save()
            return None

    def close(self, price: float, now_ms: int, reason: str = "Closed by user"):
        with self.lock:
            if not self.trade:
                return None
            return self._finish(price, now_ms, reason, cancelled=self.trade["status"] == "PENDING")

    def _finish(self, price, now_ms, reason, cancelled=False):
        t = self.trade
        pct, usd = (0.0, 0.0) if cancelled else self._pnl(t, price)
        row = {"id": t["id"], "side": t["side"], "created": _iso(t["created_ms"]),
               "opened": _iso(t["opened_ms"]) if t["opened_ms"] else "", "closed": _iso(now_ms),
               "entry": t["entry"], "exit": round(price, 2), "stop_loss": round(t["stop_loss"], 2),
               "take_profit": round(t["take_profit"], 2), "size": t["size"],
               "confidence": t["confidence"], "reason": reason, "pnl_pct": pct, "pnl_usd": usd}
        self.log.parent.mkdir(parents=True, exist_ok=True)   # the host may have wiped/recreated the folder since the trade began
        new = not self.log.exists()
        with self.log.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)
        self.trade = None
        self._save()
        return row

    def history(self):
        if not self.log.exists():
            return []
        with self.log.open(encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def snapshot(self):
        with self.lock:
            rows = []
            for r in self.history():
                try:   # a damaged row in the record must never break opening, closing or the page
                    float(r["pnl_usd"]), float(r["exit"]), float(r["entry"])
                    if r["side"] not in ("LONG", "SHORT") or r["reason"].startswith("Cancelled"):
                        continue
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
                rows.append(r)
            pnl = [float(r["pnl_usd"]) for r in rows]
            wins = sum(1 for p in pnl if p > 0)
            pts = [(1 if r["side"] == "LONG" else -1) * (float(r["exit"]) - float(r["entry"])) for r in rows]
            return {"trade": self.trade, "history": rows[-10:][::-1],
                    "stats": {"trades": len(rows), "wins": wins,
                              "win_rate": round(wins / len(rows) * 100, 1) if rows else 0,
                              "total_pnl_usd": round(sum(pnl), 2),
                              "total_points": round(sum(pts), 2),
                              "avg_points": round(sum(pts) / len(pts), 2) if pts else 0}}
