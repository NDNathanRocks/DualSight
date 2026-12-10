"""Single-user authentication for the study library: one password (STUDY_PASSWORD) -> a signed, expiring bearer token.

Bearer tokens (not cookies) mean no CSRF surface; the frontend keeps the token in localStorage on your own devices.
Changing STUDY_PASSWORD (or STUDY_SECRET) invalidates every token. Failed logins are throttled per client.
"""
import base64
import hashlib
import hmac
import ipaddress
import time
from collections import deque
from functools import lru_cache

from fastapi import HTTPException, Request

from app.config import Settings

MAX_FAILURES = 8
FAILURE_WINDOW_S = 15 * 60
GLOBAL_FAILURES = 60  # across all clients per window: slows a distributed guess to ~6k tries a day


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


def throttle_key(client: str) -> str:
    """One bucket per IPv6 /64 (one home or phone network), so rotating addresses inside it doesn't reset the count."""
    try:
        addr = ipaddress.ip_address(client)
    except ValueError:
        return client
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


class LoginThrottle:
    """Per-client and app-wide failure budgets over a sliding window. Entries expire; they are never reset in bulk,
    so flooding the table with fake clients can't wipe a real attacker's count. The app-wide budget can lock out new
    sign-ins from unknown networks for a while during an attack; networks you have signed in from in the last 30 days are
    exempt from it (they keep their own per-client limit), so an attacker can't lock you out of your own library."""

    MAX_KEYS = 5000
    MAX_TRUSTED = 200
    TRUST_S = 30 * 86_400

    def __init__(self, per_client: int = MAX_FAILURES, global_budget: int = GLOBAL_FAILURES):
        self.per_client, self.global_budget = per_client, global_budget
        self._fails: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._trusted: dict[str, float] = {}  # client key -> last successful sign-in

    def _prune(self, now: float) -> None:
        while self._all and now - self._all[0] > FAILURE_WINDOW_S:
            self._all.popleft()
        for k in [k for k, q in self._fails.items() if not q or now - q[-1] > FAILURE_WINDOW_S]:
            del self._fails[k]

    @staticmethod
    def _locked(q: deque[float] | None, limit: int, now: float) -> float:
        recent = [t for t in (q or ()) if now - t <= FAILURE_WINDOW_S]
        return FAILURE_WINDOW_S - (now - recent[-limit]) if len(recent) >= limit else 0.0

    def check(self, key: str) -> None:
        now = time.time()
        wait = self._locked(self._fails.get(key), self.per_client, now)
        if now - self._trusted.get(key, 0.0) > self.TRUST_S:
            wait = max(wait, self._locked(self._all, self.global_budget, now))
        if wait > 0:
            raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.",
                                headers={"Retry-After": str(int(wait) + 1)})

    def fail(self, key: str) -> None:
        now = time.time()
        self._all.append(now)
        self._fails.setdefault(key, deque(maxlen=self.per_client * 2)).append(now)
        if len(self._fails) > self.MAX_KEYS:
            self._prune(now)
            # Still full of live entries: evict the clients with the FEWEST failures (oldest first among those), so a
            # flood of one-off fake clients can't push out the one that is close to its limit.
            while len(self._fails) > self.MAX_KEYS:
                del self._fails[min(self._fails, key=lambda k: (len(self._fails[k]), self._fails[k][-1]))]

    def ok(self, key: str) -> None:
        self._fails.pop(key, None)
        self._trusted[key] = time.time()
        if len(self._trusted) > self.MAX_TRUSTED:
            del self._trusted[min(self._trusted, key=self._trusted.__getitem__)]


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
