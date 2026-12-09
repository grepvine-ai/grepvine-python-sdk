"""Retries in the HTTPX transport, so a retried request is the same request."""

from __future__ import annotations

import asyncio
import random
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Protocol

import httpx
from httpx._content import AsyncIteratorByteStream, IteratorByteStream
from httpx._multipart import FileField, MultipartStream

from grepvine.errors import TransportError

# Looked up on every call, so tests can replace them.
sleep = time.sleep
async_sleep = asyncio.sleep
monotonic = time.monotonic

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Set while a request sends content read from a stream that cannot be read again.
_one_way: ContextVar[bool] = ContextVar("grepvine_one_way", default=False)
# Marks a token exchange: it is retried like any request even while one-way content waits for
# it, since the exchange sends none of that content.
EXCHANGE = "grepvine_exchange"
ONE_WAY_FAILED = (
    "the content was read from a stream and cannot be sent again; call put again, or pass "
    "bytes, a Path or a seekable file so that a failed attempt can be retried"
)
ONE_SHOT_FAILED = (
    "the content was read from a stream and cannot be sent again; send the request again, or "
    "pass bytes or a seekable file so that a failed attempt can be retried"
)


def _seekable(file: object) -> bool:
    seekable = getattr(file, "seekable", None)
    try:
        return bool(seekable()) if callable(seekable) else False
    except (OSError, ValueError):
        return False


def _one_shot(stream: object) -> bool:
    """Whether httpx can send this content only once: an iterator, such as a generator or a
    file read in chunks, or a multipart upload of a file that cannot seek back to its start.
    A list of chunks, bytes and seekable files are read again for each attempt."""
    if isinstance(stream, IteratorByteStream):
        chunks = stream._stream
        return iter(chunks) is chunks
    if isinstance(stream, AsyncIteratorByteStream):
        achunks = stream._stream
        return achunks.__aiter__() is achunks
    if isinstance(stream, MultipartStream):
        return any(
            isinstance(field, FileField)
            and not isinstance(field.file, bytes | str)
            and not _seekable(field.file)
            for field in stream.fields
        )
    return False


@contextmanager
def one_way() -> Iterator[None]:
    """Send the requests made inside once: their content cannot be read a second time."""
    token = _one_way.set(True)
    try:
        yield
    finally:
        _one_way.reset(token)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """How a client retries failed requests.

    A 5xx answer or a failure to reach the service is retried until
    ``max_attempts`` attempts were made, sleeping ``backoff[n]`` seconds after
    the n-th failure (the last value repeats). A 429 answer waits
    ``Retry-After`` seconds (``default_retry_after`` when the header is
    missing, at most ``max_retry_after``), adjusted at random by up to
    ``retry_after_jitter`` of the delay either way, and does not count as an
    attempt; once a request has waited ``max_throttled_wait`` seconds in total,
    the 429 raises :class:`~grepvine.RateLimitedError`.
    """

    max_attempts: int = 3
    backoff: tuple[float, ...] = (0.1, 0.2)
    default_retry_after: float = 1.0
    max_retry_after: float = 60.0
    retry_after_jitter: float = 0.25
    max_throttled_wait: float = 600.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if not 0 <= self.retry_after_jitter < 1:
            raise ValueError("retry_after_jitter must be in [0, 1)")

    def _backoff(self, attempt: int) -> float:
        return self.backoff[min(attempt, len(self.backoff)) - 1] if self.backoff else 0.0

    def _retry_after(self, response: httpx.Response) -> float:
        header = response.headers.get("retry-after", "").strip()
        delay = float(header) if header.isdigit() and int(header) > 0 else self.default_retry_after
        delay = min(delay, self.max_retry_after)
        return delay * (1 + random.uniform(-1.0, 1.0) * self.retry_after_jitter)


class _Attempts:
    """The retry decisions for one request: how long to wait before the next attempt, or None."""

    def __init__(self, policy: RetryPolicy, request: httpx.Request) -> None:
        self.policy = policy
        self.request = request
        self.attempt = 1
        self.throttled = 0.0
        self.resent = False
        self.resent_stale = False
        # Content given to put as a stream, or to ``http`` as content httpx can read only once.
        exchange = bool(request.extensions.get(EXCHANGE))
        self.put_stream = _one_way.get() and not exchange
        self.one_way = self.put_stream or (_one_shot(request.stream) and not exchange)
        # Every write carries an idempotency key, and every attempt carries the same one.
        if request.method not in _SAFE_METHODS and "idempotency-key" not in request.headers:
            request.headers["Idempotency-Key"] = uuid.uuid4().hex

    def after_failure(self, exc: httpx.TransportError) -> float:
        if self.one_way:
            why = ONE_WAY_FAILED if self.put_stream else ONE_SHOT_FAILED
            raise TransportError(f"the request failed: {exc}; {why}", cause=exc) from exc
        if self.attempt >= self.policy.max_attempts:
            raise TransportError(
                f"the request failed after {self.attempt} attempt(s): {exc}", cause=exc
            ) from exc
        self.attempt += 1
        return self.policy._backoff(self.attempt - 1)

    def resend_refused(self, response: httpx.Response, signer: Signer | None) -> bool:
        """Whether to send the request, signed by ``signer``, once more after the service
        refused its token, with the current one; it is not counted as an attempt. A refused
        token that is still the current one is replaced once; a refused token that another
        request already replaced costs no exchange and is retried once more on top. Any further
        refusal is answered."""
        if response.status_code != 401 or signer is None or self.one_way:
            return False
        if signer.refused(self.request):
            if self.resent:
                return False
            self.resent = True
        else:
            if self.resent_stale:
                return False
            self.resent_stale = True
        return True

    def after_response(self, response: httpx.Response) -> float | None:
        if self.one_way:
            return None
        if response.status_code == 429:
            delay = self.policy._retry_after(response)
            if self.throttled + delay > self.policy.max_throttled_wait:
                return None
            self.throttled += delay
            return delay
        if response.status_code >= 500 and self.attempt < self.policy.max_attempts:
            self.attempt += 1
            return self.policy._backoff(self.attempt - 1)
        return None


class Signer(Protocol):
    """Signs requests with a short-lived token: before each attempt, retries included, and
    once more after the service refused the token."""

    def owns(self, request: httpx.Request) -> bool:
        """Whether the request, as it enters the transport, is one to sign."""

    def renew(
        self, request: httpx.Request, send: Callable[[httpx.Request], httpx.Response]
    ) -> None:
        """Renew the token if it is due, sending the exchange with ``send``, and sign."""

    async def arenew(
        self, request: httpx.Request, send: Callable[[httpx.Request], Awaitable[httpx.Response]]
    ) -> None:
        """`renew` for the asynchronous transport."""

    def refused(self, request: httpx.Request) -> bool:
        """Drop the token the service refused, unless it was already replaced; whether it was
        the current one."""


class RetryTransport(httpx.BaseTransport):
    def __init__(
        self, inner: httpx.BaseTransport, policy: RetryPolicy, signer: Signer | None = None
    ) -> None:
        self._inner = inner
        self._policy = policy
        self._signer = signer

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        attempts = _Attempts(self._policy, request)
        # Decided once: every attempt of a request the signer owns is signed again.
        signer = self._signer if self._signer and self._signer.owns(request) else None
        while True:
            if signer is not None:
                signer.renew(request, self.handle_request)
            try:
                response = self._inner.handle_request(request)
            except httpx.TransportError as exc:
                delay = attempts.after_failure(exc)
            else:
                if attempts.resend_refused(response, signer):
                    response.close()
                    continue
                if (delay_or_none := attempts.after_response(response)) is None:
                    return response
                delay = delay_or_none
                response.close()
            sleep(delay)

    def close(self) -> None:
        self._inner.close()


class AsyncRetryTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        policy: RetryPolicy,
        signer: Signer | None = None,
    ) -> None:
        self._inner = inner
        self._policy = policy
        self._signer = signer

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        attempts = _Attempts(self._policy, request)
        signer = self._signer if self._signer and self._signer.owns(request) else None
        while True:
            if signer is not None:
                await signer.arenew(request, self.handle_async_request)
            try:
                response = await self._inner.handle_async_request(request)
            except httpx.TransportError as exc:
                delay = attempts.after_failure(exc)
            else:
                if attempts.resend_refused(response, signer):
                    await response.aclose()
                    continue
                if (delay_or_none := attempts.after_response(response)) is None:
                    return response
                delay = delay_or_none
                await response.aclose()
            await async_sleep(delay)

    async def aclose(self) -> None:
        await self._inner.aclose()
