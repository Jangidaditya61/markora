"""Security helpers: login rate limiting, client IP, safe JSON parsing, number validation,
password hashing (scrypt), TOTP (2-step login) and the security-header middleware."""
import base64
import hashlib
import hmac
import math
import secrets
import struct
import time
from collections import deque

from fastapi import HTTPException, Request


# ---------------------------------------------------------------- client IP
def client_ip(request: Request) -> str:
    """Best-effort real client address. Behind a hosting proxy the platform APPENDS the connecting address to
    X-Forwarded-For, so the right-most entry is the one a visitor cannot fake. Falls back to the socket peer."""
    xff = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    if parts:
        return parts[-1][:64]
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------- login rate limit
class LoginLimiter:
    """Every login attempt is counted BEFORE the password is checked (so a burst of parallel guesses cannot slip
    through) and refunded when the login succeeds. Two buckets:
      per address: more than `ip_max` attempts in `ip_window` seconds -> that address is blocked for `ip_block` s
      global     : more than `all_max` attempts in `all_window` seconds -> everyone is blocked for `all_block` s
    The global bucket also protects against an attacker who rotates addresses."""

    def __init__(self, ip_max=5, ip_window=900, ip_block=900, all_max=20, all_window=900, all_block=300):
        self.ip_max, self.ip_window, self.ip_block = ip_max, ip_window, ip_block
        self.all_max, self.all_window, self.all_block = all_max, all_window, all_block
        self.by_ip: dict[str, deque] = {}
        self.blocked: dict[str, float] = {}
        self.all: deque = deque()
        self.all_blocked_until = 0.0

    def _trim(self, dq: deque, window: float, now: float):
        while dq and dq[0] < now - window:
            dq.popleft()

    def begin(self, ip: str, now: float | None = None):
        """Returns (retry_after_seconds, ticket). retry_after > 0 means the attempt is refused."""
        now = time.time() if now is None else now
        if self.all_blocked_until > now:
            return math.ceil(self.all_blocked_until - now), None
        if self.blocked.get(ip, 0) > now:
            return math.ceil(self.blocked[ip] - now), None
        if len(self.by_ip) > 5000:  # memory guard: forget idle addresses
            for k in [k for k, v in self.by_ip.items() if not v or v[-1] < now - self.ip_window]:
                self.by_ip.pop(k, None)
                self.blocked.pop(k, None)
        dq = self.by_ip.setdefault(ip, deque())
        self._trim(dq, self.ip_window, now)
        self._trim(self.all, self.all_window, now)
        ticket = now + secrets.randbelow(1000) / 1e9  # unique enough to refund exactly this attempt
        dq.append(ticket)
        self.all.append(ticket)
        if len(dq) > self.ip_max:
            self.blocked[ip] = now + self.ip_block
            return self.ip_block, None
        if len(self.all) > self.all_max:
            self.all_blocked_until = now + self.all_block
            return self.all_block, None
        return 0, ticket

    def success(self, ip: str, ticket):
        """A correct login clears that address's history and refunds the attempt."""
        self.by_ip.pop(ip, None)
        self.blocked.pop(ip, None)
        try:
            self.all.remove(ticket)
        except ValueError:
            pass


# ---------------------------------------------------------------- request helpers
async def safe_json(request: Request) -> dict:
    """Parse a JSON object body; anything else is a clean 400 instead of a 500."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Request body must be valid JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "Request body must be a JSON object")
    return body


def finite_number(raw, label: str, low: float = 0.0, high: float = 1e9) -> float:
    """float() that rejects NaN/inf and absurd magnitudes with a clear message."""
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{label.capitalize()} must be a number")
    if not math.isfinite(v):
        raise ValueError(f"{label.capitalize()} must be a real number")
    if abs(v) > high:
        raise ValueError(f"{label.capitalize()} is too large")
    return v


# ---------------------------------------------------------------- password hashing (scrypt)
_N, _R, _P = 2 ** 14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    """`stored` is either a scrypt hash made by hash_password() or (legacy) a plain password."""
    if stored.startswith("scrypt$"):
        try:
            _, n, r, p, salt, dk = stored.split("$")
            calc = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                                  dklen=len(base64.b64decode(dk)))
            return hmac.compare_digest(calc, base64.b64decode(dk))
        except Exception:
            return False
    return hmac.compare_digest(password.encode(), stored.encode())


# ---------------------------------------------------------------- TOTP (RFC 6238, 30 s, 6 digits, SHA-1)
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(secret: str, counter: int) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** 6)


class Totp:
    """Checks a 6-digit code, allowing one 30 s step of clock drift. A code can be used only once."""

    def __init__(self, secret: str):
        self.secret = secret.strip().replace(" ", "")
        self.last_step = -1

    def verify(self, code: str, now: float | None = None) -> bool:
        code = str(code or "").strip().replace(" ", "")
        if len(code) != 6 or not code.isdigit():
            return False
        step = int((time.time() if now is None else now) // 30)
        for s in (step - 1, step, step + 1):
            if hmac.compare_digest(_hotp(self.secret, s), code):
                if s <= self.last_step:
                    return False  # replay of a code that was already used
                self.last_step = s
                return True
        return False


# ---------------------------------------------------------------- security headers
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self' https://fapi.binance.com wss://fstream.binance.com; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")

SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
HSTS = "max-age=31536000; includeSubDomains"
