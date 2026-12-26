"""Explicit local trust boundary. This is not a hosted OAuth authorization server."""
import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

import jwt

from .models import DomainError

ISSUER = "flight-workbench-local"
AUDIENCE = "flight-mcp"


@dataclass(frozen=True)
class Caller:
    subject: str
    scopes: frozenset[str]


def issue_token(key: str, subject: str = "demo-traveler", scopes=None, ttl=900):
    if len(key) < 32:
        raise ValueError("use a signing key of at least 32 characters")
    now = int(time.time())
    return jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": subject,
                       "scope": " ".join(scopes or ["flights:read", "booking:write"]),
                       "iat": now, "exp": now + ttl}, key, algorithm="HS256")


def verify_token(token: str, key: str, scope: str) -> Caller:
    try:
        claims = jwt.decode(token, key, algorithms=["HS256"], audience=AUDIENCE,
                            issuer=ISSUER, options={"require": ["exp", "iat", "sub", "scope", "iss", "aud"]})
        if not isinstance(claims["sub"], str) or not re.fullmatch(r"[\w-]{1,64}", claims["sub"]):
            raise ValueError("invalid subject")
        if not isinstance(claims["scope"], str):
            raise ValueError("invalid scopes")
        caller = Caller(claims["sub"], frozenset(claims["scope"].split()))
    except (jwt.PyJWTError, ValueError, TypeError):
        raise DomainError("UNAUTHORIZED", "The trusted host must supply a valid access token.") from None
    if scope not in caller.scopes:
        raise DomainError("FORBIDDEN", "The caller lacks the required permission.")
    return caller


class RateLimiter:
    def __init__(self, limit=30, window=60.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self.calls = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, caller: str):
        with self.lock:
            now = self.clock()
            queue = self.calls[caller]
            while queue and queue[0] <= now - self.window:
                queue.popleft()
            if len(queue) >= self.limit:
                raise DomainError("RATE_LIMITED", "Caller tool budget exhausted; wait before retrying.", True)
            queue.append(now)


def signature(key: str, method: str, path: str, body: bytes, timestamp: str, nonce: str, caller: str):
    message = "\n".join([method, path, hashlib.sha256(body).hexdigest(), timestamp, nonce, caller])
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


class SignatureVerifier:
    def __init__(self, key: str, clock=time.time):
        self.key, self.clock = key, clock
        self.used = {}
        self.lock = threading.Lock()

    def verify(self, request):
        try:
            stamp, nonce, caller = (request.headers[k] for k in ["x-timestamp", "x-nonce", "x-caller"])
            now = self.clock()
            if abs(now - int(stamp)) > 30 or not re.fullmatch(r"[\w-]{1,64}", caller):
                raise ValueError()
            expected = signature(self.key, request.method, request.url.path, request.content, stamp, nonce, caller)
            if not hmac.compare_digest(expected, request.headers["x-signature"]):
                raise ValueError()
            with self.lock:
                self.used = {n: t for n, t in self.used.items() if now - t <= 60}
                if nonce in self.used:
                    raise ValueError()
                self.used[nonce] = now
            return caller
        except (KeyError, ValueError):
            raise DomainError("PARTNER_AUTH", "Invalid or replayed partner signature.") from None


def pkce_challenge(verifier: str):
    if not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier):
        raise ValueError("invalid PKCE verifier")
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


class DemoAuthorizationCodes:
    """Local PKCE exchange model used by the host demo, not user authentication."""
    def __init__(self, key: str, clock=time.time):
        self.key, self.clock, self.codes = key, clock, {}
        self.lock = threading.Lock()

    def authorize(self, caller: str, challenge: str, *, client_id: str, redirect_uri: str, approved: bool):
        if not approved or client_id != "local-host" or redirect_uri != "http://127.0.0.1/callback":
            raise DomainError("CONSENT_REQUIRED", "Explicit local host approval and registered client are required.")
        code = secrets.token_urlsafe(32)
        with self.lock:
            self.codes[code] = (caller, challenge, client_id, redirect_uri, self.clock() + 60)
        return code

    def exchange(self, code: str, verifier: str, client_id: str, redirect_uri: str):
        with self.lock:
            row = self.codes.pop(code, None)
        if not row or row[4] <= self.clock() or row[2:4] != (client_id, redirect_uri):
            raise DomainError("INVALID_GRANT", "Expired, mismatched or consumed authorization code.")
        try:
            matches = hmac.compare_digest(row[1], pkce_challenge(verifier))
        except ValueError:
            matches = False
        if not matches:
            raise DomainError("INVALID_GRANT", "PKCE proof rejected.")
        return issue_token(self.key, row[0])

