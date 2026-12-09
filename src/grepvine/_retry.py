"""Retry decisions for the clients' ``send``, which retries the same request: every attempt
goes through authentication again, so it is signed as it is sent."""

from __future__ import annotations

import asyncio
import io
import random
import time
import uuid
from dataclasses import dataclass

import httpx
from httpx._content import AsyncIteratorByteStream, IteratorByteStream
from httpx._multipart import FileField, MultipartStream

from grepvine.errors import TransportError

# Looked up on every call, so tests can replace them.
sleep = time.sleep
async_sleep = asyncio.sleep
monotonic = time.monotonic

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Marks a request whose content put reads from a stream: a failure of it says to call put again.
ONE_WAY = "grepvine_one_way"
_FROM_TRANSPORT = "_grepvine_from_transport"
ONE_WAY_FAILED = (
    "the content was read from a stream and cannot be sent again; call put again, or pass "
    "bytes, a Path or a seekable file so that a failed attempt can be retried"
)
ONE_SHOT_FAILED = (
    "the content was read from a stream and cannot be sent again; send the request again, or "
    "pass bytes, or a seekable file as a multipart upload, so that a failed attempt can be "
    "retried"
)


def _rewindable(file: object) -> bool:
    """Whether httpx can send a multipart file again from its start: it seeks it back to 0, and
    reads on from where it is when that fails. A file says so with ``seekable()``; one without
    it is tried with a seek that moves nowhere."""
    seekable = getattr(file, "seekable", None)
    if callable(seekable):
        try:
            return bool(seekable())
        except (OSError, ValueError):
            return False
    seek = getattr(file, "seek", None)
    if not callable(seek):
        return False
    try:
        seek(0, io.SEEK_CUR)
    except (OSError, ValueError, TypeError):
        return False
    return True


def _replayable_stream(stream: object) -> bool:
    """Whether httpx can send this content again: bytes, a form or JSON, a list of chunks, or
    a multipart upload of files that can seek back to their start. Anything else, such as an
    iterator, a file read in chunks or a stream of the caller's own, is sent once."""
    if isinstance(stream, httpx.ByteStream):
        return True
    if isinstance(stream, IteratorByteStream):
        chunks = stream._stream
        return iter(chunks) is not chunks
    if isinstance(stream, AsyncIteratorByteStream):
        achunks = stream._stream
        return achunks.__aiter__() is not achunks
    if isinstance(stream, MultipartStream):
        return all(
            not isinstance(field, FileField)
            or isinstance(field.file, bytes | str)
            or _rewindable(field.file)
            for field in stream.fields
        )
    return False


def replayable(request: httpx.Request) -> bool:
    """Whether the request's content can be sent again. Decided before the request is first
    sent: a transport may buffer content it reads."""
    return _replayable_stream(request.stream)


def mark_transport_error(exc: httpx.TransportError) -> None:
    """Mark an error a transport raised: only those are retried, not the same error raised by
    an event hook or anything else running inside a send."""
    exc.__dict__[_FROM_TRANSPORT] = True


def from_transport(exc: httpx.TransportError) -> bool:
    return bool(exc.__dict__.get(_FROM_TRANSPORT))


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
        # Content given to put as a stream, or to ``http`` as content httpx can read only once.
        self.put_stream = bool(request.extensions.get(ONE_WAY))
        self.one_way = not replayable(request)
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
