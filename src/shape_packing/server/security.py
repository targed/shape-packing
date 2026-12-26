"""Lightweight in-process security controls for the Shape Packing Coordinator.

Provides bounded LRU token-bucket rate limiting, short TTL caching for read endpoints,
ASGI request body size limits, security headers, and Azure proxy client IP extraction.
"""
from __future__ import annotations

import ipaddress
import os
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def _normalize_client_ip(raw_ip: str) -> str:
    """Strip IPv4 :port and collapse IPv6 addresses to /64 to curb bucket-eviction bypasses."""
    s = raw_ip.strip()[:64]
    if not s:
        return "unknown"
    if s.startswith("[") and "]" in s:
        s = s[1 : s.index("]")]
    elif s.count(":") == 1 and "." in s:
        s = s.split(":", 1)[0]
    try:
        ip = ipaddress.ip_address(s)
        if isinstance(ip, ipaddress.IPv6Address):
            return str(ipaddress.IPv6Network(f"{ip}/64", strict=False).network_address)
        return str(ip)
    except ValueError:
        return s[:64]


def sanitize_untrusted_text(value: Optional[str], max_len: int) -> Optional[str]:
    """Strip ASCII/C1 controls, Unicode Cc/Cf (bidi, zero-width), and Tag block (U+E0000..U+E007F)."""
    if value is None or not isinstance(value, str):
        return None
    cleaned = "".join(
        ch for ch in value.strip()
        if unicodedata.category(ch) not in ("Cc", "Cf")
        and not (0xE0000 <= ord(ch) <= 0xE007F)
    )
    return cleaned[:max_len] if cleaned else None


def validate_public_source_url(value: Optional[str], max_len: int = 500) -> Optional[str]:
    """Validate optional http(s) attribution URL, blocking creds and loopback/private/link-local hosts."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("source_url must be a string")
    trimmed = value.strip()
    if not trimmed:
        return None
    if any(unicodedata.category(ch) in ("Cc", "Cf") or (0xE0000 <= ord(ch) <= 0xE007F) for ch in trimmed):
        raise ValueError("source_url contains invalid control characters")
    parsed = urlsplit(trimmed)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("source_url must use http:// or https://")
    if parsed.username or parsed.password:
        raise ValueError("source_url must not include embedded credentials")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host == "localhost" or host.endswith(".localhost"):
        raise ValueError("source_url must not target localhost")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        raise ValueError("source_url must not target private or reserved IP ranges")
    if len(trimmed) > max_len:
        raise ValueError(f"source_url exceeds maximum length of {max_len}")
    return trimmed


def get_client_ip(request: Request) -> str:
    """Extract client IP, preferring Azure App Service headers only behind a trusted proxy."""
    trust_proxy = bool(
        os.environ.get("WEBSITE_INSTANCE_ID")
        or os.environ.get("SHAPE_PACKING_TRUST_PROXY_HEADERS", "").strip().lower() in ("1", "true", "yes")
    )
    if trust_proxy:
        azure_ip = request.headers.get("x-azure-clientip", "").strip()
        if azure_ip:
            return _normalize_client_ip(azure_ip)
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            # Azure App Service appends proxy hops to the right; X-Azure-ClientIP takes precedence above.
            return _normalize_client_ip(xff.split(",")[0])
    if request.client and request.client.host:
        return _normalize_client_ip(str(request.client.host))
    return "unknown"


class TokenBucketRateLimiter:
    """Thread-safe bounded-LRU token-bucket rate limiter."""

    def __init__(self, rate_per_sec: float, capacity: float, max_keys: int = 10_000) -> None:
        self.rate_per_sec = float(rate_per_sec)
        self.capacity = float(capacity)
        self.max_keys = int(max_keys)
        self._buckets: OrderedDict[str, Tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key: str, cost: float = 1.0) -> Tuple[bool, int]:
        """Consume `cost` tokens for `key`. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            tokens, last_ts = self._buckets.get(key, (self.capacity, now))
            elapsed = max(0.0, now - last_ts)
            tokens = min(self.capacity, tokens + elapsed * self.rate_per_sec)
            if tokens >= cost:
                tokens -= cost
                self._buckets[key] = (tokens, now)
                self._buckets.move_to_end(key)
                while len(self._buckets) > self.max_keys:
                    self._buckets.popitem(last=False)
                return True, 0

            self._buckets[key] = (tokens, now)
            self._buckets.move_to_end(key)
            while len(self._buckets) > self.max_keys:
                self._buckets.popitem(last=False)
            deficit = cost - tokens
            retry_after = max(1, int(deficit / self.rate_per_sec) + 1) if self.rate_per_sec > 0 else 60
            return False, retry_after


class TTLCache:
    """Thread-safe bounded-LRU TTL cache for expensive read-only endpoints."""

    def __init__(self, ttl_seconds: float = 10.0, max_items: int = 256) -> None:
        self.ttl_seconds = float(ttl_seconds)
        self.max_items = int(max_items)
        self._store: OrderedDict[str, Tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires_at, value = item
            if now >= expires_at:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: str, value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            self._store[key] = (now + self.ttl_seconds, value)
            self._store.move_to_end(key)
            while len(self._store) > self.max_items:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


class BodySizeLimitMiddleware:
    """ASGI middleware enforcing per-path maximum request body sizes."""

    def __init__(self, app: ASGIApp, path_limits: Dict[str, int], default_limit: int = 16_384) -> None:
        self.app = app
        self.path_limits = dict(path_limits)
        self.default_limit = int(default_limit)

    def _limit_for_path(self, path: str) -> int:
        return self.path_limits.get(path, self.default_limit)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        if method in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return

        limit = self._limit_for_path(scope.get("path", ""))
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        raw_cl = headers.get(b"content-length")
        if raw_cl is not None:
            try:
                if int(raw_cl) > limit:
                    resp = JSONResponse({"detail": "Request payload too large"}, status_code=413)
                    await resp(scope, receive, send)
                    return
            except ValueError:
                resp = JSONResponse({"detail": "Invalid Content-Length header"}, status_code=400)
                await resp(scope, receive, send)
                return

        received_bytes = 0
        too_large = False

        async def limited_receive() -> Message:
            nonlocal received_bytes, too_large
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body", b"")
                received_bytes += len(body)
                if received_bytes > limit:
                    too_large = True
                    raise _PayloadTooLargeError()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _PayloadTooLargeError:
            if too_large:
                resp = JSONResponse({"detail": "Request payload too large"}, status_code=413)
                await resp(scope, receive, send)


class _PayloadTooLargeError(Exception):
    """Internal sentinel raised when streamed request body exceeds limit."""


class SecurityHeadersMiddleware:
    """ASGI middleware attaching defensive response headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-content-type-options", b"nosniff"))
                headers.append((b"x-frame-options", b"DENY"))
                headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                if path in ("/api/v1/export/db", "/api/v1/workers/register", "/mcp"):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
