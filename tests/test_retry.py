"""Retries happen in the client's send, one request at a time: 429 waits, 5xx and connection
failures back off."""

from __future__ import annotations

import io
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest

import grepvine
from grepvine.models import File
from tests.conftest import Clock, CutOff, Flavor, Service, connect, error, index_json

pytestmark = pytest.mark.anyio


def ok() -> httpx.Response:
    return httpx.Response(200, json=index_json())


async def test_429_waits_for_retry_after(fx: Flavor, service: Service, clock: Clock) -> None:
    service.reply(
        error(429, "rate_limited", **{"Retry-After": "3"}), error(429, "rate_limited"), ok()
    )
    assert (await fx.run(fx.client.indexes.get("acme", "docs"))).name == "docs"
    # The second answer has no Retry-After and waits the policy's default.
    assert clock.sleeps == [3.0, 1.0]


async def test_429_wait_is_bounded_and_jittered(kind: str, service: Service, clock: Clock) -> None:
    policy = grepvine.RetryPolicy(max_retry_after=10, retry_after_jitter=0.2)
    service.reply(error(429, "rate_limited", **{"Retry-After": "120"}), ok())
    async with connect(kind, service, retry=policy) as fx:
        await fx.run(fx.client.indexes.get("acme", "docs"))
    [wait] = clock.sleeps
    assert 8.0 <= wait <= 12.0


async def test_429_gives_up_after_the_wait_budget(
    kind: str, service: Service, clock: Clock
) -> None:
    policy = grepvine.RetryPolicy(retry_after_jitter=0, max_throttled_wait=10)
    service.route = lambda request: error(429, "rate_limited", **{"Retry-After": "4"})
    async with connect(kind, service, retry=policy) as fx:
        with pytest.raises(grepvine.RateLimitedError):
            await fx.run(fx.client.indexes.get("acme", "docs"))
    assert clock.sleeps == [4.0, 4.0]
    assert len(service.requests) == 3


async def test_5xx_backs_off_then_succeeds(fx: Flavor, service: Service, clock: Clock) -> None:
    service.reply(error(503, "unavailable"), error(500, "internal"), ok())
    await fx.run(fx.client.indexes.get("acme", "docs"))
    assert clock.sleeps == [0.1, 0.2]


async def test_5xx_on_every_attempt(fx: Flavor, service: Service, clock: Clock) -> None:
    service.route = lambda request: error(503, "unavailable")
    with pytest.raises(grepvine.ServerError):
        await fx.run(fx.client.indexes.get("acme", "docs"))
    assert len(service.requests) == 3
    assert clock.sleeps == [0.1, 0.2]


async def test_connection_failures_back_off(fx: Flavor, service: Service, clock: Clock) -> None:
    service.reply(httpx.ConnectError("refused"), ok())
    await fx.run(fx.client.indexes.get("acme", "docs"))
    assert clock.sleeps == [0.1]


async def test_connection_failures_become_transport_error(fx: Flavor, service: Service) -> None:
    service.reply(*[httpx.ReadTimeout("slow")] * 3)
    with pytest.raises(grepvine.TransportError) as raised:
        await fx.run(fx.client.indexes.get("acme", "docs"))
    assert isinstance(raised.value.__cause__, httpx.ReadTimeout)
    assert len(service.requests) == 3


async def test_4xx_is_not_retried(fx: Flavor, service: Service, clock: Clock) -> None:
    service.reply(error(404, "not_found"))
    with pytest.raises(grepvine.NotFoundError):
        await fx.run(fx.client.indexes.get("acme", "docs"))
    assert clock.sleeps == [] and len(service.requests) == 1


async def test_writes_keep_one_idempotency_key_across_retries(fx: Flavor, service: Service) -> None:
    service.reply(
        error(503, "unavailable"),
        error(429, "rate_limited"),
        httpx.Response(201, json=index_json()),
    )
    await fx.run(fx.client.indexes.create("acme", name="docs"))
    keys = {request.headers["Idempotency-Key"] for request in service.requests}
    assert len(service.requests) == 3 and len(keys) == 1
    assert len(keys.pop()) >= 16


async def test_each_write_gets_its_own_key(fx: Flavor, service: Service) -> None:
    service.route = lambda request: httpx.Response(200, json={"results": []})
    await fx.run(fx.client.documents.delete_batch("acme", "docs", objects=[]))
    await fx.run(fx.client.documents.delete_batch("acme", "docs", objects=[]))
    first, second = (request.headers["Idempotency-Key"] for request in service.requests)
    assert first != second


async def test_a_given_idempotency_key_is_kept(fx: Flavor, service: Service) -> None:
    service.reply(error(500, "internal"), httpx.Response(200, json={"results": []}))
    body = File(payload=io.BytesIO(b""))
    await fx.run(fx.client.documents.put_batch("acme", "docs", body=body, idempotency_key="k" * 16))
    assert [request.headers["Idempotency-Key"] for request in service.requests] == ["k" * 16] * 2


async def test_reads_carry_no_idempotency_key(fx: Flavor, service: Service) -> None:
    service.reply(ok())
    await fx.run(fx.client.indexes.get("acme", "docs"))
    assert "Idempotency-Key" not in service.requests[0].headers


def test_policy_validation() -> None:
    with pytest.raises(ValueError):
        grepvine.RetryPolicy(max_attempts=0)
    with pytest.raises(ValueError):
        grepvine.RetryPolicy(retry_after_jitter=1.0)


async def test_a_redirect_is_followed_and_only_the_failed_hop_retried(
    fx: Flavor, service: Service, clock: Clock
) -> None:
    # A write answered 303 is never sent again: only the GET it leads to is retried.
    service.reply(
        httpx.Response(303, headers={"Location": "/v1/result"}),
        error(503, "unavailable"),
        ok(),
    )
    response = await fx.run(fx.client.http.post("/write", content=b"x", follow_redirects=True))
    assert response.status_code == 200
    assert [(r.method, r.url.path) for r in service.requests] == [
        ("POST", "/v1/write"),
        ("GET", "/v1/result"),
        ("GET", "/v1/result"),
    ]
    assert [r.status_code for r in response.history] == [303]


async def test_too_many_redirects(fx: Flavor, service: Service) -> None:
    service.route = lambda request: httpx.Response(302, headers={"Location": "/v1/again"})
    with pytest.raises(httpx.TooManyRedirects):
        await fx.run(fx.client.http.get("/again", follow_redirects=True))
    assert len(service.requests) == fx.client.http.max_redirects + 1


async def test_a_hook_error_is_not_retried(kind: str, service: Service, clock: Clock) -> None:
    # A transport error raised by a response hook, not by the transport, stops the request.
    service.route = lambda request: ok()
    timeout = httpx.ReadTimeout("the hook's own request timed out")

    def hook(response: httpx.Response) -> None:
        raise timeout

    async def ahook(response: httpx.Response) -> None:
        raise timeout

    async with connect(kind, service) as fx:
        fx.client.http.event_hooks["response"].append(hook if kind == "sync" else ahook)
        with pytest.raises(httpx.ReadTimeout):
            await fx.run(fx.client.http.post("/write", content=b"x"))
    assert len(service.requests) == 1


class _OneShot(httpx.SyncByteStream, httpx.AsyncByteStream):
    """A stream of the caller's own that can be read once."""

    def __init__(self) -> None:
        self.reads = 0

    def __iter__(self):  # type: ignore[no-untyped-def]
        self.reads += 1
        yield b"once"

    async def __aiter__(self):  # type: ignore[no-untyped-def]
        self.reads += 1
        yield b"once"


async def test_a_stream_of_the_callers_own_is_sent_once(fx: Flavor, service: Service) -> None:
    service.reply(error(503, "unavailable"), ok())
    stream = _OneShot()
    request = httpx.Request("POST", "https://api.grepvine.ai/v1/write", stream=stream)
    with pytest.raises(grepvine.ServerError):
        await fx.run(fx.client.http.send(request))
    assert stream.reads == 1
    assert len(service.requests) == 1


class _NoRewind:
    """A file-like object with seek that raises, and no seekable(): httpx reads on from where
    it is after the first attempt, so it can be sent once only."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, size: int = -1) -> bytes:
        data, self._data = self._data, b""
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        raise io.UnsupportedOperation("seek")


async def test_a_file_that_cannot_rewind_is_sent_once(fx: Flavor, service: Service) -> None:
    service.reply(error(503, "unavailable"), ok())
    upload = {"f": ("a", _NoRewind(b"data"))}
    with pytest.raises(grepvine.ServerError):
        await fx.run(fx.client.http.post("/write", files=upload))
    assert len(service.requests) == 1


async def test_a_redirect_url_with_credentials_does_not_replace_them(
    fx: Flavor, service: Service
) -> None:
    # A user name and password in a redirect's URL are not used: the next hop to the same
    # origin keeps the client's own Authorization.
    service.reply(
        httpx.Response(302, headers={"Location": "https://u:p@api.grepvine.ai/v1/target"}),
        ok(),
    )
    await fx.run(fx.client.http.get("/start", follow_redirects=True))
    assert [r.headers.get("Authorization") for r in service.requests] == ["Bearer gvk_test"] * 2


async def test_a_redirect_cut_off_is_a_transport_error(fx: Flavor, service: Service) -> None:
    service.reply(httpx.Response(307, headers={"Location": "/v1/next"}, stream=CutOff()))
    with pytest.raises(grepvine.TransportError, match="the answer could not be read"):
        await fx.run(fx.client.http.get("/start", follow_redirects=True))


class _Wrapper:
    """An iterable over a one-shot source, such as a progress bar around an iterator: each
    __iter__ is new, but the chunks are there only once."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._it = iter(chunks)

    def __iter__(self) -> Iterator[bytes]:
        yield from self._it


async def test_an_iterable_over_a_one_shot_source_is_sent_once(service: Service) -> None:
    service.reply(error(503, "unavailable"), ok())
    async with connect("sync", service) as fx:
        with pytest.raises(grepvine.ServerError):
            await fx.run(fx.client.http.post("/write", content=_Wrapper([b"abc", b"def"])))
    assert [r.content for r in service.requests] == [b"abcdef"]


async def test_each_redirect_carries_the_hops_before_it(fx: Flavor, service: Service) -> None:
    service.reply(
        httpx.Response(302, headers={"Location": "/v1/b"}),
        httpx.Response(302, headers={"Location": "/v1/c"}),
        ok(),
    )
    response = await fx.run(fx.client.http.get("/a", follow_redirects=True))
    assert [len(hop.history) for hop in response.history] == [0, 1]


class _Broken(httpx.SyncByteStream, httpx.AsyncByteStream):
    """A body cut off before its first byte, which records whether it was closed."""

    def __init__(self) -> None:
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        raise httpx.ReadError("connection reset")
        yield b""  # pragma: no cover

    async def __aiter__(self) -> AsyncIterator[bytes]:
        raise httpx.ReadError("connection reset")
        yield b""  # pragma: no cover

    def close(self) -> None:
        self.closed = True

    async def aclose(self) -> None:
        self.closed = True


async def test_a_redirect_cut_off_is_closed(fx: Flavor, service: Service) -> None:
    stream = _Broken()
    service.reply(httpx.Response(307, headers={"Location": "/v1/next"}, stream=stream))
    with pytest.raises(grepvine.TransportError):
        await fx.run(fx.client.http.get("/start", follow_redirects=True))
    assert stream.closed
