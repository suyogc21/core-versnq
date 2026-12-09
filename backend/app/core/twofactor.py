"""TOTP two-factor authentication. Secrets are encrypted at rest with TOTP_ENCRYPTION_KEY."""

import re
import time

import pyotp
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.core.ratelimit import get_redis

ISSUER = "Versync Core"
_CODE = re.compile(r"^\d{6}$")


def _fernet() -> Fernet:
    return Fernet(get_settings().totp_encryption_key.encode())


def new_secret() -> str:
    return pyotp.random_base32()


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(stored: str) -> str:
    return _fernet().decrypt(stored.encode()).decode()


def verify_code(secret: str, code: str) -> bool:
    """Accepts the current code and one step either side (clock drift)."""
    return bool(_CODE.match(code)) and pyotp.TOTP(secret).verify(code, valid_window=1)


async def verify_code_once(who: str, secret: str, code: str) -> bool:
    """verify_code for signing in: each code works once (a code seen by someone else can't open
    a second session in its 90-second window). `who`: "user:<id>" or "staff:<id>"."""
    if not _CODE.match(code):
        return False
    totp, now = pyotp.TOTP(secret), time.time()
    for drift in (0, -1, 1):
        at = now + drift * totp.interval
        if totp.verify(code, for_time=at):
            step = int(at // totp.interval)
            return bool(await get_redis().set(f"totp:used:{who}:{step}", "1", nx=True, ex=180))
    return False


def provisioning_uri(secret: str, account: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=ISSUER)
