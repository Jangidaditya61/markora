"""Turn on two-step login (authenticator app code).

    python tools/totp_setup.py

Prints a secret and an otpauth link. Add the secret to Google Authenticator / Authy / 1Password
(choose "enter a setup key", type: time-based), then set the environment variable
    BOT_TOTP_SECRET
in your hosting settings. Keep the secret private; anyone with it can make valid codes.
"""
import sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.security import new_totp_secret  # noqa: E402

secret = new_totp_secret()
print("Setup key (type into your authenticator app):", " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)))
print("otpauth link:", f"otpauth://totp/{quote('Markora:trader')}?secret={secret}&issuer=Markora")
print("\nThen set this environment variable on your host:\n")
print("BOT_TOTP_SECRET=" + secret)
