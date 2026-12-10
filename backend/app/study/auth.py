"""Single-user authentication for the study library: one password (STUDY_PASSWORD) -> a signed, expiring bearer token.

Bearer tokens (not cookies) mean no CSRF surface; the frontend keeps the token in localStorage on your own devices.
Changing STUDY_PASSWORD (or STUDY_SECRET) invalidates every token. Failed logins are throttled per client.
"""
import base64
import hashlib
import hmac
import time
from collections import deque
from functools import lru_cache

from fastapi import HTTPException, Request

from app.config import Settings

MAX_FAILURES = 8
FAILURE_WINDOW_S = 15 * 60


@lru_cache(maxsize=4)
def _derive(password: str) -> bytes:
    # scrypt (memory-hard) so a leaked token can't be used to guess the password offline at hash speed.
    return hashlib.scrypt(password.encode(), salt=b"dualsight-study-token-v1", n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


def _secret(s: Settings) -> bytes:
    if s.study_secret:
        return s.study_secret.encode()
    return _derive(s.study_password or "")


def issue(s: Settings) -> tuple[str, float]:
    exp = int(time.time() + s.study_token_days * 86_400)
    sig = hmac.new(_secret(s), f"study:{exp}".encode(), hashlib.sha256).digest()
    return f"{exp}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}", float(exp)


def valid(s: Settings, token: str) -> bool:
    try:
        exp_s, sig = token.split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < time.time():
        return False
    want = base64.urlsafe_b64encode(hmac.new(_secret(s), f"study:{exp}".encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return hmac.compare_digest(want, sig)


class LoginThrottle:
    def __init__(self):
        self._fails: dict[str, deque[float]] = {}

    def check(self, key: str) -> None:
        q = self._fails.get(key)
        now = time.time()
        while q and now - q[0] > FAILURE_WINDOW_S:
            q.popleft()
        if q and len(q) >= MAX_FAILURES:
            raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.",
                                headers={"Retry-After": str(int(FAILURE_WINDOW_S - (now - q[0])) + 1)})

    def fail(self, key: str) -> None:
        self._fails.setdefault(key, deque()).append(time.time())
        if len(self._fails) > 5000:
            self._fails.clear()

    def ok(self, key: str) -> None:
        self._fails.pop(key, None)


def check_password(s: Settings, given: str) -> bool:
    if not s.study_password:
        return False
    return hmac.compare_digest(hashlib.sha256(given.encode()).digest(), hashlib.sha256(s.study_password.encode()).digest())


def require(request: Request) -> None:
    study = getattr(request.app.state, "study", None)
    if study is None:
        raise HTTPException(503, "The study library is not enabled on this server.")
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer ") or not valid(study.settings, auth[7:].strip()):
        raise HTTPException(401, "Sign in to your study library.")
