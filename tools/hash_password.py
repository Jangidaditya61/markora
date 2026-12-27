"""Make a password hash so the plain password never has to sit in your hosting settings.

    python tools/hash_password.py

It asks for the password (typing is hidden) and prints one line to paste into Render/Railway/Fly as
    BOT_AUTH_PASSWORD_HASH
Then delete BOT_AUTH_PASSWORD there. The hash is safe to store; the password cannot be recovered from it.
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.security import hash_password  # noqa: E402

pw = getpass.getpass("New password (min 12 characters): ")
if len(pw) < 12:
    sys.exit("Too short. Use at least 12 characters.")
if pw != getpass.getpass("Type it again: "):
    sys.exit("The two passwords do not match.")
print("\nSet this environment variable:\n")
print("BOT_AUTH_PASSWORD_HASH=" + hash_password(pw))
