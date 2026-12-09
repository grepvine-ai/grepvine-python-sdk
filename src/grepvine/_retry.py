"""Retry decisions for the clients' ``send``, which retries the same request: every attempt
goes through authentication again, so it is signed as it is sent."""

from __future__ import annotations

import asyncio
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
# Marks a request whose content put reads from a stream that cannot be read again: it is sent
# once. A request extension, so that a token exchange made for it is still retried.
ONE_WAY = "grepvine_one_way"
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
    """Whether httpx can send a multipart file again: it seeks every file that has ``seek``
    back to its start, which works unless ``seekable()`` says it cannot."""
    if not hasattr(file, "seek"):
        return False
    seekable = getattr(file, "seekable", None)
    if not callable(seekable):
        return True
    try:
        return bool(seekable())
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
            and not _rewindable(field.file)
            for field in stream.fields
        )
    return False


def replayable(request: httpx.Request) -> bool:
    """Whether the request's content can be sent again: not put's stream, nor content httpx
    can read only once. Decided before the request is first sent."""
    return not request.extensions.get(ONE_WAY) and not _one_shot(request.stream)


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
