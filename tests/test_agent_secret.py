"""An agent secret is exchanged for a token, renewed before it expires, and never sent elsewhere."""

from __future__ import annotations

import asyncio
import io
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

import grepvine
from grepvine import _retry
from tests.conftest import Clock, CutOff, Service, connect, error, index_json

pytestmark = pytest.mark.anyio
SECRET = "gvs_0123456789abcdefghij"


class Agent:
    """A service that exchanges SECRET for numbered tokens and answers index requests.

    With a clock, it refuses a token at or after its expiry, as the service does. ``answers``
    are the next answers to index requests, before the default one; ``exchanges`` are the
    next answers of the token endpoint."""

    def __init__(self, delay: float = 0.0, clock: Clock | None = None) -> None:
        self.service = Service()
        self.service.route = self.route
        self.tokens = 0
        self.delay = delay
        self.clock = clock
        self.expiry: dict[str, float] = {}
        self.refuse: str | None = None
        self.answers: list[httpx.Response | Callable[[], httpx.Response]] = []
        self.exchanges: list[httpx.Response] = []
        # Each index request's token as it arrived: a retry is the same request, signed again.
        self.sent: list[str | None] = []
        # The timeout each exchange was sent with.
        self.exchange_timeouts: list[object] = []
        # Seconds to wait before answering each next index request, in arrival order.
        self.delays: list[float] = []
        self.lifetime = 900
        # Requests that reached another origin, which refuses them all, or answers with
        # ``elsewhere_answer`` when set.
        self.elsewhere: list[httpx.Request] = []
        self.elsewhere_answer: httpx.Response | None = None

    def route(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.grepvine.ai":
            self.elsewhere.append(request)
            return self.elsewhere_answer or error(401, "unauthenticated")
        if request.url.path == "/v1/moved":
            return httpx.Response(307, headers={"Location": "https://elsewhere.example/moved"})
        if request.url.path == "/oauth/token":
            form = parse_qs(request.content.decode())
            assert form == {"grant_type": ["client_credentials"], "client_secret": [SECRET]}
            self.exchange_timeouts.append(request.extensions.get("timeout"))
            if self.exchanges:
                return self.exchanges.pop(0)
            time.sleep(self.delay)
            self.tokens += 1
            token = f"gvt_{self.tokens}"
            if self.clock:
                self.expiry[f"Bearer {token}"] = self.clock.now + self.lifetime
            return httpx.Response(
                200,
                json={
                    "access_token": token,
                    "token_type": "Bearer",
                    "expires_in": self.lifetime,
                    "scope": "search read",
                },
            )
        bearer = request.headers.get("Authorization")
        self.sent.append(bearer)
        if self.delays:
            time.sleep(self.delays.pop(0))
        if bearer == self.refuse:
            return error(401, "unauthenticated")
        if self.clock and bearer and self.clock.now >= self.expiry[bearer]:
            return error(401, "unauthenticated", "the agent token is not valid or has expired")
        if self.answers:
            answer = self.answers.pop(0)
            return answer if isinstance(answer, httpx.Response) else answer()
        return httpx.Response(200, json=index_json())

    def bearers(self) -> list[str | None]:
        """The token each index request carried; the secret never leaves the token endpoint."""
        data = [r for r in self.service.requests if r.url.path != "/oauth/token"]
        for request in data:
            assert SECRET not in str(request.headers) + request.content.decode() + str(request.url)
        return self.sent


async def get(fx: object) -> None:
    await fx.run(fx.client.indexes.get(organization="acme", index="docs"))  # type: ignore[attr-defined]


async def test_exchanges_once_and_renews_before_expiry(kind: str, clock: Clock) -> None:
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        await get(fx)
        clock.now += 719
        await get(fx)
        clock.now += 1
        await get(fx)
    token = agent.service.requests[0]
    assert str(token.url) == "https://api.grepvine.ai/oauth/token"
    assert "Authorization" not in token.headers
    assert agent.tokens == 2
    assert agent.bearers() == ["Bearer gvt_1"] * 3 + ["Bearer gvt_2"]


async def test_a_refused_token_is_exchanged_and_the_request_sent_once_more(kind: str) -> None:
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        agent.refuse = "Bearer gvt_1"
        await get(fx)
        await get(fx)
    assert agent.tokens == 2
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1", "Bearer gvt_2", "Bearer gvt_2"]
    resent = [r for r in agent.service.requests if r.url.path != "/oauth/token"][1]
    assert agent.service.requests.count(resent) == 2  # the same request, signed again


async def test_a_second_refusal_is_an_authentication_error(kind: str) -> None:
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        agent.answers = [error(401, "unauthenticated")] * 2
        with pytest.raises(grepvine.AuthenticationError):
            await get(fx)
        await get(fx)
    # Refused twice: no third attempt, and the next request exchanges the secret again.
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1", "Bearer gvt_2", "Bearer gvt_3"]


async def test_streamed_content_is_not_sent_again_after_a_refusal(kind: str) -> None:
    agent = Agent()
    agent.answers = [error(401, "unauthenticated")]

    def chunks() -> Iterator[bytes]:
        yield b"once"

    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        content = chunks() if kind == "sync" else achunks()
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(fx.client.index("acme/docs").put("a.txt", content))
        await get(fx)
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_2"]


async def achunks() -> AsyncIterator[bytes]:
    yield b"once"


def once() -> Iterator[bytes]:
    yield b"once"


async def test_an_exchange_for_streamed_content_is_retried(kind: str) -> None:
    # The exchange sends none of the stream, so it is retried like any request.
    agent = Agent()
    agent.exchanges = [error(503, "unavailable")]
    agent.answers = [httpx.Response(200, json={"key": "a.txt", "revision": "r1"})]
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        content = once() if kind == "sync" else achunks()
        result = await fx.run(fx.client.index("acme/docs").put("a.txt", content))
    assert result.revision == "r1"
    assert agent.tokens == 1
    assert agent.bearers() == ["Bearer gvt_1"]


async def test_a_request_with_its_own_auth_keeps_it(kind: str) -> None:
    # A request sent through ``client.http`` with its own credentials is neither signed with
    # the agent token nor sent again when it is refused.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await fx.run(fx.client.http.get("/organizations/acme/indexes/docs", auth=("u", "p")))
        agent.answers = [error(401, "unauthenticated")]
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(fx.client.http.get("/organizations/acme/indexes/docs", auth=("u", "p")))
    assert agent.tokens == 0
    assert agent.bearers() == [httpx.BasicAuth("u", "p")._auth_header] * 2


async def test_the_token_never_follows_a_redirect_to_another_origin(kind: str) -> None:
    # httpx drops the header on a redirect to another origin; the token must not come back
    # before an attempt, nor a new one after that origin refuses the request.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(fx.client.http.get("/moved", follow_redirects=True))
    assert [r.headers.get("Authorization") for r in agent.elsewhere] == [None]
    assert agent.tokens == 1


async def test_the_secret_never_follows_a_redirect_of_the_token_endpoint(kind: str) -> None:
    # Even on a request that follows redirects, the exchange does not.
    agent = Agent()
    moved = {"Location": "https://elsewhere.example/oauth/token"}
    agent.exchanges = [httpx.Response(307, headers=moved)]
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        with pytest.raises(grepvine.APIError):
            await fx.run(fx.client.http.get("/organizations", follow_redirects=True))
    assert agent.elsewhere == []


async def test_a_request_to_another_origin_gets_no_token(kind: str) -> None:
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(fx.client.http.get("https://elsewhere.example/other"))
    assert [r.headers.get("Authorization") for r in agent.elsewhere] == [None]
    assert agent.tokens == 1


async def test_a_short_token_is_renewed_at_half_its_lifetime(kind: str, clock: Clock) -> None:
    agent = Agent()
    agent.lifetime = 120
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 59
        await get(fx)
        clock.now += 1
        await get(fx)
    assert agent.bearers() == ["Bearer gvt_1"] * 2 + ["Bearer gvt_2"]


async def test_a_signed_request_sent_again_with_its_own_auth_keeps_it() -> None:
    agent = Agent()
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        request = fx.client.http.build_request("GET", "/organizations/acme/indexes/docs")
        fx.client.http.send(request)
        fx.client.http.send(request, auth=httpx.BasicAuth("u", "p"))
    assert agent.bearers() == ["Bearer gvt_1", httpx.BasicAuth("u", "p")._auth_header]


async def test_content_from_an_iterator_is_not_sent_again(kind: str) -> None:
    # Given straight to ``http``, outside put: neither resent after a refusal nor retried.
    agent = Agent()
    agent.answers = [error(401, "unauthenticated"), error(503, "unavailable")]

    def content() -> Iterator[bytes]:
        yield b"once"

    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        path = "/organizations/acme/indexes/docs"
        for expected in (grepvine.AuthenticationError, grepvine.ServerError):
            body = content() if kind == "sync" else achunks()
            with pytest.raises(expected):
                await fx.run(fx.client.http.post(path, content=body))
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_2"]


async def test_a_request_outliving_many_tokens_is_still_signed_with_the_current_one(
    kind: str,
) -> None:
    # While a request waits to retry, the client moves on through nine tokens and the
    # service stops taking the first: the retry goes out with the latest.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        auth = fx.client.http.auth

        def nine_tokens_later() -> httpx.Response:
            for n in range(9):
                body = {"access_token": f"gvt_r{n}", "expires_in": 900}
                auth._keep(httpx.Response(200, json=body), _retry.monotonic())
            agent.refuse = "Bearer gvt_1"
            return error(503, "unavailable")

        agent.answers = [nine_tokens_later]
        await get(fx)
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1", "Bearer gvt_r8"]


class _CutOff(httpx.SyncByteStream, httpx.AsyncByteStream):
    """A body that breaks off after its first bytes."""

    def __iter__(self) -> Iterator[bytes]:
        yield b'{"access_'
        raise httpx.RemoteProtocolError("peer closed connection")

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'{"access_'
        raise httpx.RemoteProtocolError("peer closed connection")


async def test_a_token_answer_cut_off_is_a_transport_error(kind: str) -> None:
    agent = Agent()
    agent.exchanges = [httpx.Response(200, stream=_CutOff())]
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        with pytest.raises(grepvine.TransportError, match="token answer could not be read"):
            await get(fx)
    assert agent.bearers() == []


async def test_a_refusal_does_not_wait_for_an_exchange_in_progress() -> None:
    # Dropping a refused token never takes the exchange's lock, so a refused request never
    # waits for an exchange while it still holds its connection.
    agent = Agent()
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.indexes.get("acme", "docs")
        auth = fx.client.http.auth
        with auth._lock:
            thread = threading.Thread(target=auth._drop, args=("gvt_1",))
            thread.start()
            thread.join(timeout=5)
            assert not thread.is_alive()
        assert auth._fresh() is None


class _Pipe(io.RawIOBase):
    """A raw stream that has seek, like every io object, but cannot seek."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        n = min(len(buffer), len(self._data))
        buffer[:n], self._data = self._data[:n], self._data[n:]
        return n


class _Unseekable:
    """A file-like object that can be read once and cannot seek."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, size: int = -1) -> bytes:
        data, self._data = self._data, b""
        return data


async def test_content_is_resent_only_when_it_can_be_read_again(kind: str) -> None:
    # Straight to ``http``: a seekable file (and, with the sync client, a list of chunks) is
    # resent in full after a refusal; a file that cannot seek is not.
    agent = Agent()
    path = "/organizations/acme/indexes/docs"
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        if kind == "sync":
            agent.refuse = "Bearer gvt_1"
            fx.client.http.post(path, content=[b"chunk-1.", b"chunk-2."])
        agent.refuse = agent.sent[-1]
        await fx.run(fx.client.http.post(path, files={"f": ("a", io.BytesIO(b"seekable"))}))
        agent.refuse = agent.sent[-1]
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(fx.client.http.post(path, files={"f": ("a", _Unseekable(b"once"))}))
        agent.refuse = None
        agent.answers = [error(401, "unauthenticated")]
        pipe = io.BufferedReader(_Pipe(b"piped"))
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(fx.client.http.post(path, files={"f": ("a", pipe)}))
    posts = [
        r.content
        for r in agent.service.requests
        if r.method == "POST" and r.url.path == f"/v1{path}"
    ]
    expected = [b"chunk-1.chunk-2."] * 2 if kind == "sync" else []
    assert [c for c in posts if c.startswith(b"chunk")] == expected
    assert sum(b"seekable" in c for c in posts) == 2
    assert sum(b"once" in c for c in posts) == 1
    assert sum(b"piped" in c for c in posts) == 1


async def test_a_refusal_of_a_replaced_token_does_not_use_up_the_resend(kind: str) -> None:
    # Refused for a token another request already replaced, then for the current one, which
    # was revoked meanwhile: the request is still sent once more with a fresh token.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        auth = fx.client.http.auth

        def replaced_and_revoked() -> httpx.Response:
            auth._keep(
                httpx.Response(200, json={"access_token": "gvt_x", "expires_in": 900}),
                _retry.monotonic(),
            )
            agent.refuse = "Bearer gvt_x"
            return error(401, "unauthenticated")

        agent.answers = [replaced_and_revoked]
        await get(fx)
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1", "Bearer gvt_x", "Bearer gvt_2"]


class _Rewindable:
    """A file-like object with seek but no seekable(), which httpx rewinds."""

    def __init__(self, data: bytes) -> None:
        self._data, self._at = data, 0

    def read(self, size: int = -1) -> bytes:
        data = self._data[self._at :] if size < 0 else self._data[self._at : self._at + size]
        self._at += len(data)
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        self._at = offset
        return offset


async def test_a_file_with_seek_is_retried_in_full(kind: str) -> None:
    agent = Agent()
    path = "/organizations/acme/indexes/docs"
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        agent.answers = [error(503, "unavailable")]
        upload = {"f": ("a", _Rewindable(b"rewound"))}
        await fx.run(fx.client.http.post(path, files=upload))
    posts = [
        r.content
        for r in agent.service.requests
        if r.method == "POST" and r.url.path == f"/v1{path}"
    ]
    assert sum(b"rewound" in c for c in posts) == 2


async def test_the_exchange_follows_no_redirect_on_a_client_that_does(kind: str) -> None:
    agent = Agent()
    moved = {"Location": "https://elsewhere.example/oauth/token"}
    agent.exchanges = [httpx.Response(307, headers=moved)]
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.http.follow_redirects = True
        with pytest.raises(grepvine.APIError):
            await get(fx)
    assert agent.elsewhere == []


async def test_a_refusal_of_a_replaced_token_earns_one_extra_resend_only(kind: str) -> None:
    # Refused twice for tokens another request had already replaced: one extra resend, then
    # the refusal is the answer.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        auth = fx.client.http.auth

        def replaced(name: str) -> Callable[[], httpx.Response]:
            def answer() -> httpx.Response:
                auth._keep(
                    httpx.Response(200, json={"access_token": name, "expires_in": 900}),
                    _retry.monotonic(),
                )
                return error(401, "unauthenticated")

            return answer

        agent.answers = [replaced("gvt_x"), replaced("gvt_y")]
        with pytest.raises(grepvine.AuthenticationError):
            await get(fx)
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1", "Bearer gvt_x"]


async def test_a_refusal_after_a_redirect_resends_that_hop_only(kind: str) -> None:
    # The write is answered 303 and never sent again; the GET it leads to is refused for its
    # token and sent once more with a new one.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        agent.answers = [
            httpx.Response(303, headers={"Location": "/v1/organizations/acme/indexes/docs"}),
            error(401, "unauthenticated"),
        ]
        response = await fx.run(fx.client.http.post("/write", content=b"x", follow_redirects=True))
    assert response.status_code == 200
    data = [r for r in agent.service.requests if r.url.path != "/oauth/token"]
    assert [r.method for r in data] == ["GET", "POST", "GET", "GET"]
    assert agent.bearers() == ["Bearer gvt_1"] * 3 + ["Bearer gvt_2"]
    assert [r.status_code for r in response.history] == [303]


async def test_a_redirect_back_from_another_origin_is_not_signed(kind: str) -> None:
    # Another host points the request back at the service: that hop goes without the token.
    agent = Agent()
    back = "https://api.grepvine.ai/v1/organizations/acme/indexes/docs"
    agent.elsewhere_answer = httpx.Response(307, headers={"Location": back})
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(
                fx.client.http.get("https://elsewhere.example/back", follow_redirects=True)
            )
    assert [r.headers.get("Authorization") for r in agent.elsewhere] == [None]
    assert agent.bearers() == ["Bearer gvt_1", None]


class _Body:
    """Content with read() and an __iter__ that starts afresh: httpx reads it, and never
    rewinds it, so it can be sent once only."""

    def __init__(self, data: bytes) -> None:
        self._chunks = iter([data])

    def read(self, size: int = -1) -> bytes:
        return next(self._chunks, b"")

    def __iter__(self) -> Iterator[bytes]:
        return iter([self.read()])


def test_a_file_given_as_content_is_rewound_or_sent_once() -> None:
    # A seekable file is rewound before it is sent again, after a 503 and after a refusal, as
    # requests and botocore do; content read once is sent once.
    agent = Agent()
    path = "/organizations/acme/indexes/docs"
    with grepvine.Client(
        agent_secret=SECRET,
        trust_env=False,
        retry=grepvine.RetryPolicy(retry_after_jitter=0.0),
        transport=httpx.MockTransport(agent.service.handle),
    ) as client:
        client.indexes.get("acme", "docs")
        agent.answers = [error(503, "unavailable")]
        client.http.put(path, content=io.BytesIO(b"whole document"))
        agent.refuse = "Bearer gvt_1"
        client.http.put(path, content=io.BytesIO(b"whole document"))
        agent.refuse = None
        agent.answers = [error(503, "unavailable")]
        with pytest.raises(grepvine.ServerError):
            client.http.put(path, content=_Body(b"read once"))
    puts = [r.content for r in agent.service.requests if r.method == "PUT"]
    assert puts == [b"whole document"] * 4 + [b"read once"]


async def test_a_resend_is_not_counted_as_an_attempt(kind: str) -> None:
    # Refused, then two 503s: the default three attempts still reach the answer.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        agent.answers = [error(401, "unauthenticated"), *[error(503, "unavailable")] * 2]
        await get(fx)
    assert agent.tokens == 2
    assert agent.bearers() == ["Bearer gvt_1"] * 2 + ["Bearer gvt_2"] * 3


async def test_threads_renewing_before_an_attempt_share_one_exchange(clock: Clock) -> None:
    # Attempts that find the token due at the same time share one exchange: the check is
    # repeated under the lock.
    agent = Agent(delay=0.05)
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.indexes.get("acme", "docs")
        auth = fx.client.http.auth
        clock.now += 720
        tokens: list[str] = []
        threads = [threading.Thread(target=lambda: tokens.append(auth._token())) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert agent.tokens == 2
    assert tokens == ["gvt_2"] * 8


async def test_a_retry_after_waiting_renews_the_token(kind: str, clock: Clock) -> None:
    # Signed a second before renewal, then told twice to wait 30 seconds: the token falls due
    # while the request waits, so the retry is signed again with a new one.
    agent = Agent(clock=clock)
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 719
        agent.answers = [error(429, "rate_limited", **{"Retry-After": "30"})] * 2
        await get(fx)
    assert agent.tokens == 2
    assert agent.bearers() == ["Bearer gvt_1"] * 2 + ["Bearer gvt_2"] * 2


async def test_a_retry_after_a_slow_failure_renews_the_token(kind: str, clock: Clock) -> None:
    agent = Agent(clock=clock)

    def slow_failure() -> httpx.Response:
        clock.now += 45
        return error(503, "unavailable")

    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 700
        agent.answers = [slow_failure, slow_failure]
        await get(fx)
    assert agent.bearers() == ["Bearer gvt_1"] * 2 + ["Bearer gvt_2"] * 2


async def test_a_refused_exchange_before_a_retry_is_an_authentication_error(
    kind: str, clock: Clock
) -> None:
    # A 200-second token is renewed after 100 seconds and kept after a failed renewal only
    # until 140: the retry after the wait, at 159, raises the failure.
    agent = Agent(clock=clock)
    agent.lifetime = 200
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 99
        agent.answers = [error(429, "rate_limited", **{"Retry-After": "60"})]
        refused = {"error": "invalid_client", "error_description": "the agent secret is not valid"}
        agent.exchanges = [httpx.Response(401, json=refused)]
        with pytest.raises(grepvine.AuthenticationError) as caught:
            await get(fx)
    assert caught.value.code == "invalid_client"
    assert agent.bearers() == ["Bearer gvt_1"] * 2


async def test_an_invalid_secret_is_an_authentication_error() -> None:
    service = Service()
    body = {"error": "invalid_client", "error_description": "the agent secret is not valid"}
    service.reply(httpx.Response(401, json=body))
    async with connect("sync", service, api_key=None, agent_secret=SECRET) as fx:
        with pytest.raises(grepvine.AuthenticationError) as caught:
            await get(fx)
    assert (caught.value.code, caught.value.message) == (
        "invalid_client",
        "the agent secret is not valid",
    )


async def test_threads_share_one_exchange() -> None:
    agent = Agent(delay=0.05)
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        threads = [
            threading.Thread(target=fx.client.indexes.get, args=("acme", "docs")) for _ in range(8)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert agent.tokens == 1
    assert agent.bearers() == ["Bearer gvt_1"] * 8


def threads_get(client: grepvine.Client, count: int = 8) -> None:
    errors: list[BaseException] = []

    def run() -> None:
        try:
            client.indexes.get("acme", "docs")
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []


async def test_threads_share_one_renewal(clock: Clock) -> None:
    agent = Agent(delay=0.05)
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.indexes.get("acme", "docs")
        clock.now += 720
        threads_get(fx.client)
    assert agent.tokens == 2
    assert agent.bearers() == ["Bearer gvt_1"] + ["Bearer gvt_2"] * 8


async def test_threads_refused_together_share_one_exchange() -> None:
    # Every thread may be refused with the old token, before or after another one replaced
    # it: only a refusal of the current token drops it, so the secret is exchanged once.
    agent = Agent(delay=0.05)
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.indexes.get("acme", "docs")
        agent.refuse = "Bearer gvt_1"
        threads_get(fx.client)
    assert agent.tokens == 2
    assert agent.bearers().count("Bearer gvt_2") == 8


async def test_tasks_renew_and_are_refused_together_with_one_exchange(clock: Clock) -> None:
    agent = Agent()

    async def handle(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.01)
        return agent.service.handle(request)

    async with grepvine.AsyncClient(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        await client.indexes.get("acme", "docs")
        clock.now += 720
        await asyncio.gather(*(client.indexes.get("acme", "docs") for _ in range(8)))
        agent.refuse = "Bearer gvt_2"
        await asyncio.gather(*(client.indexes.get("acme", "docs") for _ in range(8)))
    assert agent.tokens == 3
    assert agent.bearers().count("Bearer gvt_3") == 8


async def test_a_late_refusal_of_a_replaced_token_keeps_the_new_one() -> None:
    # Both requests carry gvt_1. The fast one is refused, renews to gvt_2 and succeeds; the
    # slow one is refused only afterwards, and must not drop gvt_2 and exchange again.
    agent = Agent()
    delays = iter([0.0, 0.2, 0.01])  # the first request, then the slow and the fast one

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/oauth/token":
            await asyncio.sleep(next(delays, 0.0))
        return agent.service.handle(request)

    async with grepvine.AsyncClient(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        await client.indexes.get("acme", "docs")
        agent.refuse = "Bearer gvt_1"
        await asyncio.gather(*(client.indexes.get("acme", "docs") for _ in range(2)))
    assert agent.tokens == 2
    # first request; fast refused, fast resent; slow refused late, slow resent
    assert agent.bearers() == [f"Bearer gvt_{n}" for n in (1, 1, 2, 1, 2)]


async def test_threads_refused_late_keep_the_new_token() -> None:
    # As test_a_late_refusal_of_a_replaced_token_keeps_the_new_one, with threads: whichever
    # thread arrives first is answered slowly, and is refused after the other one renewed.
    agent = Agent()
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.indexes.get("acme", "docs")
        agent.refuse = "Bearer gvt_1"
        agent.delays = [0.2, 0.01]
        threads_get(fx.client, 2)
    assert agent.tokens == 2
    assert agent.bearers() == [f"Bearer gvt_{n}" for n in (1, 1, 1, 2, 2)]


async def test_a_token_that_is_not_due_is_used_without_waiting() -> None:
    # A request whose token is not due never waits for the lock an exchange holds.
    agent = Agent()
    async with connect("sync", agent.service, api_key=None, agent_secret=SECRET) as fx:
        fx.client.indexes.get("acme", "docs")
        with fx.client.http.auth._lock:
            thread = threading.Thread(target=fx.client.indexes.get, args=("acme", "docs"))
            thread.start()
            thread.join(timeout=5)
            assert not thread.is_alive()
    assert agent.bearers() == ["Bearer gvt_1"] * 2


async def test_exchanges_have_the_client_timeout(kind: str) -> None:
    # Both the exchange made when a request is signed and the one made after a refusal.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET, timeout=7.5) as fx:
        await get(fx)
        agent.refuse = "Bearer gvt_1"
        await get(fx)
    assert agent.tokens == 2
    assert agent.exchange_timeouts == [httpx.Timeout(7.5).as_dict()] * 2


@pytest.mark.parametrize(
    "answer",
    [
        {"access_token": "gvt_x", "token_type": "Bearer"},
        {"access_token": "gvt_x", "expires_in": 0},
        {"access_token": "gvt_x", "expires_in": -5},
        {"access_token": "gvt_x", "expires_in": "soon"},
        {"access_token": "gvt_x", "expires_in": "900"},
        {"access_token": "gvt_x", "expires_in": True},
        {"access_token": "gvt_x", "expires_in": None},
        {"expires_in": 900},
        {"access_token": "", "expires_in": 900},
    ],
)
async def test_an_exchange_without_a_valid_expiry_is_an_error(
    kind: str, answer: dict[str, object]
) -> None:
    agent = Agent()
    agent.exchanges = [httpx.Response(200, json=answer, headers={"X-Request-Id": "r1"})]
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        with pytest.raises(grepvine.APIError) as caught:
            await get(fx)
        await get(fx)
    assert (caught.value.code, caught.value.request_id) == ("invalid_token_response", "r1")
    assert agent.bearers() == ["Bearer gvt_1"]  # nothing sent before a valid exchange


async def test_tasks_share_one_exchange() -> None:
    agent = Agent()

    async def handle(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.01)
        return agent.service.handle(request)

    async with grepvine.AsyncClient(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        await asyncio.gather(*(client.indexes.get("acme", "docs") for _ in range(8)))
    assert agent.tokens == 1
    assert agent.bearers() == ["Bearer gvt_1"] * 8


async def test_a_failed_renewal_keeps_the_current_token(
    kind: str, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    # As botocore does in its advisory window: a renewal that fails leaves the current token in
    # use while more than a minute of its lifetime is left, and the next request tries again.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 721
        agent.exchanges = [error(401, "invalid_client", "the agent secret is not valid")]
        with caplog.at_level("WARNING", logger="grepvine"):
            await get(fx)
        await get(fx)
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1", "Bearer gvt_2"]
    assert agent.tokens == 2
    assert [r.getMessage() for r in caplog.records] == [
        "agent token renewal failed; using the current token"
    ]


async def test_after_two_failed_renewals_the_token_is_kept_without_trying(
    kind: str, clock: Clock
) -> None:
    # Two renewals in a row failed: the current token is sent without another exchange until
    # its last minute, when one more is tried.
    agent = Agent()
    refused = error(401, "invalid_client", "the agent secret is not valid")
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 721
        agent.exchanges = [refused, refused]
        for _ in range(4):
            await get(fx)
        assert len(agent.exchange_timeouts) == 3
        clock.now += 120  # 841: less than a minute left
        await get(fx)
    assert len(agent.exchange_timeouts) == 4
    assert agent.bearers() == ["Bearer gvt_1"] * 5 + ["Bearer gvt_2"]


async def test_an_early_renewal_is_one_attempt_bounded_by_the_time_left(
    kind: str, clock: Clock
) -> None:
    # While the token can be kept, renewing it is one attempt, with no wait after a 429, and
    # its time limit is the time left until the token's last minute: its failure comes while
    # the token can still be sent.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET, timeout=60) as fx:
        await get(fx)
        clock.now += 800  # 40 seconds before the last minute
        agent.exchanges = [error(503, "unavailable")]
        await get(fx)
        agent.exchanges = [error(429, "rate_limited", **{"Retry-After": "30"})]
        await get(fx)
    assert agent.exchange_timeouts[1:] == [httpx.Timeout(40.0).as_dict()] * 2
    assert clock.sleeps == []
    assert agent.bearers() == ["Bearer gvt_1"] * 3


async def test_a_refusal_cut_off_is_a_transport_error(kind: str) -> None:
    agent = Agent()
    agent.answers = [httpx.Response(401, stream=CutOff())]
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        with pytest.raises(grepvine.TransportError, match="the answer could not be read"):
            await get(fx)


class Renewal:
    """A token endpoint that renews early with ``early`` and answers a full exchange with
    a new token; records whether each exchange was a single attempt."""

    def __init__(self, early: Callable[[Any], httpx.Response]) -> None:
        self.early = early
        self.single: list[bool] = []
        self.tokens = 0
        self.auth: Any = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            single = bool(request.extensions.get(_retry.SINGLE))
            self.single.append(single)
            if single:
                return self.early(self.auth)
            self.tokens += 1
            return httpx.Response(
                200, json={"access_token": f"gvt_{self.tokens}", "expires_in": 900}
            )
        return httpx.Response(200, json=index_json())


async def renew_through(kind: str, clock: Clock, renewal: Renewal) -> None:
    """Exchange a first token, then request again 800 seconds later."""
    options: dict[str, Any] = {
        "agent_secret": SECRET,
        "trust_env": False,
        "retry": grepvine.RetryPolicy(retry_after_jitter=0.0),
        "transport": httpx.MockTransport(renewal.handle),
    }
    if kind == "sync":
        with grepvine.Client(**options) as client:
            renewal.auth = client.http.auth
            client.indexes.get("acme", "docs")
            clock.now += 800
            client.indexes.get("acme", "docs")
    else:
        async with grepvine.AsyncClient(**options) as aclient:
            renewal.auth = aclient.http.auth
            await aclient.indexes.get("acme", "docs")
            clock.now += 800
            await aclient.indexes.get("acme", "docs")


async def test_an_early_renewal_timed_out_at_its_limit_keeps_the_token(
    kind: str, clock: Clock
) -> None:
    # Its time limit ends where the token can no longer be kept: a failure there still
    # leaves the token in use.
    def early(auth: Any) -> httpx.Response:
        clock.now += 40
        raise httpx.ReadTimeout("timed out")

    renewal = Renewal(early)
    await renew_through(kind, clock, renewal)
    assert renewal.single == [False, True]
    assert renewal.tokens == 1


async def test_an_early_renewal_failed_well_past_its_limit_exchanges_in_full(
    kind: str, clock: Clock
) -> None:
    # A failure more than half a minute into the token's last minute is followed by an
    # exchange with retries, instead of raising the single attempt's failure.
    def early(auth: Any) -> httpx.Response:
        clock.now += 71
        raise httpx.ReadTimeout("timed out")

    renewal = Renewal(early)
    await renew_through(kind, clock, renewal)
    assert renewal.single == [False, True, False]
    assert renewal.tokens == 2


async def test_an_early_renewal_failed_after_a_refusal_exchanges_in_full(
    kind: str, clock: Clock
) -> None:
    # Another request's refusal dropped the token while the early renewal ran: with no token
    # to keep, a 429 to that attempt leads to an exchange with retries, not an error.
    def early(auth: Any) -> httpx.Response:
        auth._drop("gvt_1")
        return error(429, "rate_limited", **{"Retry-After": "1"})

    renewal = Renewal(early)
    await renew_through(kind, clock, renewal)
    assert renewal.single == [False, True, False]
    assert renewal.tokens == 2


async def test_an_exchange_in_the_last_minute_is_retried(kind: str, clock: Clock) -> None:
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 841
        agent.exchanges = [error(503, "unavailable")]
        await get(fx)
    assert len(agent.exchange_timeouts) == 3
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_2"]


def test_a_token_lifetime_is_counted_from_the_attempt_that_got_it(clock: Clock) -> None:
    # The first attempt of the exchange takes 100 seconds and fails; the token of the second
    # is renewed 720 seconds after that one was sent, and a success clears the failure.
    exchanges: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            exchanges.append(clock.now)
            if len(exchanges) == 1:
                clock.now += 100
                return error(503, "unavailable")
            return httpx.Response(
                200, json={"access_token": f"gvt_{len(exchanges)}", "expires_in": 900}
            )
        return httpx.Response(200, json=index_json())

    with grepvine.Client(
        agent_secret=SECRET,
        trust_env=False,
        retry=grepvine.RetryPolicy(backoff=(0.0,)),
        transport=httpx.MockTransport(handle),
    ) as client:
        client.indexes.get("acme", "docs")
        auth = client.http.auth
        assert isinstance(auth, grepvine._client._AgentToken)
        assert auth._failed is None
        clock.now += 719
        client.indexes.get("acme", "docs")
        assert len(exchanges) == 2
        clock.now += 1
        client.indexes.get("acme", "docs")
    assert len(exchanges) == 3


async def test_a_redirect_keeps_a_callers_own_authorization_elsewhere(kind: str) -> None:
    # On an upgrade from http to https of another host, httpx keeps the Authorization header
    # the caller set; the agent token, which never signed it, takes nothing away.
    seen: list[str | None] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "gvt_1", "expires_in": 900})
        seen.append(request.headers.get("Authorization"))
        if request.url.scheme == "http":
            return httpx.Response(301, headers={"Location": "https://other.example/x"})
        return httpx.Response(200)

    options: dict[str, Any] = {
        "agent_secret": SECRET,
        "trust_env": False,
        "transport": httpx.MockTransport(handle),
    }
    headers = {"Authorization": "Bearer callers-own"}
    url = "http://other.example/x"
    if kind == "sync":
        with grepvine.Client(**options) as client:
            client.http.get(url, headers=headers, follow_redirects=True)
    else:
        async with grepvine.AsyncClient(**options) as aclient:
            await aclient.http.get(url, headers=headers, follow_redirects=True)
    assert seen == ["Bearer callers-own"] * 2


def test_a_token_lifetime_is_counted_from_the_exchange_send(clock: Clock) -> None:
    # A slow answer does not shift the token's times past the service's.
    answers = iter([20.0])

    def handle(request: httpx.Request) -> httpx.Response:
        clock.now += next(answers, 0.0)  # the answer takes this long
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "gvt_1", "expires_in": 900})
        return httpx.Response(200, json=index_json())

    with grepvine.Client(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        sent = clock.now
        client.indexes.get("acme", "docs")
        auth = client.http.auth
        assert isinstance(auth, grepvine._client._AgentToken)
        _, renew_at, keep_until = auth._current
    assert (renew_at, keep_until) == (sent + 720, sent + 840)


async def test_a_failed_renewal_is_raised_in_the_last_minute(kind: str, clock: Clock) -> None:
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        clock.now += 841
        agent.exchanges = [error(401, "invalid_client", "the agent secret is not valid")]
        with pytest.raises(grepvine.AuthenticationError):
            await get(fx)
    assert agent.bearers() == ["Bearer gvt_1"]


async def test_a_refused_token_is_not_kept_when_renewing_fails(kind: str) -> None:
    # A token the service refused is never the fallback, however much of its lifetime is left.
    agent = Agent()
    async with connect(kind, agent.service, api_key=None, agent_secret=SECRET) as fx:
        await get(fx)
        agent.refuse = "Bearer gvt_1"
        agent.exchanges = [error(401, "invalid_client", "the agent secret is not valid")]
        with pytest.raises(grepvine.AuthenticationError) as caught:
            await get(fx)
    assert caught.value.code == "invalid_client"
    assert agent.bearers() == ["Bearer gvt_1", "Bearer gvt_1"]


def test_threads_waiting_on_a_failed_renewal_keep_the_current_token(clock: Clock) -> None:
    # Threads that waited for a renewal that failed go on with the current token too.
    tokens: list[str] = []
    refusals = [0]

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            if tokens:
                time.sleep(0.1)
                refusals[0] += 1
                return error(401, "invalid_client", "the agent secret is not valid")
            tokens.append("gvt_1")
            return httpx.Response(200, json={"access_token": "gvt_1", "expires_in": 900})
        return httpx.Response(200, json=index_json())

    errors: list[BaseException] = []
    with grepvine.Client(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        client.indexes.get("acme", "docs")
        clock.now += 721

        def run() -> None:
            try:
                client.indexes.get("acme", "docs")
            except BaseException as exc:  # noqa: BLE001 - checked below
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert errors == []
    assert refusals == [1]


async def test_an_early_renewal_cancelled_by_a_deadline_counts_as_failed(clock: Clock) -> None:
    # Callers whose deadline is shorter than a hanging renewal cancel it: after two, requests
    # use the current token without trying again, instead of renewing and timing out each time.
    exchanges: list[bool] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            exchanges.append(bool(request.extensions.get(_retry.SINGLE)))
            if len(exchanges) > 1:
                await asyncio.sleep(10)
            return httpx.Response(200, json={"access_token": "gvt_1", "expires_in": 900})
        return httpx.Response(200, json=index_json())

    async with grepvine.AsyncClient(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        await client.indexes.get("acme", "docs")
        clock.now += 721
        for _ in range(2):
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(client.indexes.get("acme", "docs"), 0.05)
        await asyncio.wait_for(client.indexes.get("acme", "docs"), 1)
    assert exchanges == [False, True, True]


async def test_an_unfollowed_upgrade_to_https_carries_no_token(kind: str) -> None:
    # The next request httpx builds for a redirect from http to https keeps Authorization;
    # handed back unfollowed, it goes without the agent token, as a followed one does.
    agent = Agent()
    upgraded = "https://api.grepvine.ai/v1/organizations/acme/indexes/docs"
    agent.answers = [httpx.Response(307, headers={"Location": upgraded})]
    async with connect(
        kind, agent.service, api_key=None, agent_secret=SECRET, endpoint="http://api.grepvine.ai"
    ) as fx:
        response = await fx.run(fx.client.http.get("/organizations/acme/indexes/docs"))
    assert response.next_request is not None
    assert "Authorization" not in response.next_request.headers


async def test_an_upgrade_to_https_drops_the_token(kind: str) -> None:
    # httpx keeps Authorization on a redirect from http to https of the same host, but the hop
    # has left the service's origin and is never signed again: it goes without the token.
    agent = Agent()
    upgraded = "https://api.grepvine.ai/v1/organizations/acme/indexes/docs"
    agent.answers = [httpx.Response(307, headers={"Location": upgraded})]
    async with connect(
        kind, agent.service, api_key=None, agent_secret=SECRET, endpoint="http://api.grepvine.ai"
    ) as fx:
        with pytest.raises(grepvine.AuthenticationError):
            await fx.run(
                fx.client.http.get("/organizations/acme/indexes/docs", follow_redirects=True)
            )
    assert agent.bearers() == ["Bearer gvt_1", None]
    assert agent.tokens == 1


def failing_exchange(exchanges: list[float]) -> Callable[[httpx.Request], httpx.Response]:
    """A token endpoint that answers invalid_client; other requests succeed."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            exchanges.append(time.monotonic())
            return error(401, "invalid_client", "the agent secret is not valid")
        return httpx.Response(200, json=index_json())

    return answer


def test_threads_waiting_on_a_failed_exchange_share_its_error() -> None:
    # Threads that waited for an exchange that failed raise its error, instead of each
    # repeating the exchange in turn; a later request exchanges again.
    exchanges: list[float] = []
    answer = failing_exchange(exchanges)

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            time.sleep(0.1)
        return answer(request)

    errors: list[BaseException] = []
    with grepvine.Client(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:

        def run() -> None:
            try:
                client.indexes.get("acme", "docs")
            except BaseException as exc:  # noqa: BLE001 - checked below
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(exchanges) == 1
        with pytest.raises(grepvine.AuthenticationError):
            client.indexes.get("acme", "docs")
    assert len(exchanges) == 2
    assert [type(e) for e in errors] == [grepvine.AuthenticationError] * 8


async def test_tasks_waiting_on_a_failed_exchange_share_its_error() -> None:
    exchanges: list[float] = []
    answer = failing_exchange(exchanges)

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            await asyncio.sleep(0.05)
        return answer(request)

    async with grepvine.AsyncClient(
        agent_secret=SECRET, trust_env=False, transport=httpx.MockTransport(handle)
    ) as client:
        results = await asyncio.gather(
            *(client.indexes.get("acme", "docs") for _ in range(8)), return_exceptions=True
        )
        assert len(exchanges) == 1
        with pytest.raises(grepvine.AuthenticationError):
            await client.indexes.get("acme", "docs")
    assert len(exchanges) == 2
    assert [type(r) for r in results] == [grepvine.AuthenticationError] * 8


def test_environment_secret_wins_over_a_file_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / ".grepvine/config.yaml"
    config.parent.mkdir()
    config.write_text("api_key: gvk_file\n")
    config.chmod(0o600)
    monkeypatch.setenv("GREPVINE_AGENT_SECRET", SECRET)
    settings = grepvine.Client().settings
    assert (settings.api_key, settings.agent_secret) == (None, SECRET)
    assert SECRET not in repr(settings) and "gvs_0123****" in repr(settings)


def test_one_source_with_both_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(grepvine.ConfigurationError, match="not both"):
        grepvine.Client(api_key="gvk_x", agent_secret=SECRET)
    config = tmp_path / "both.yaml"
    config.write_text(f"api_key: gvk_file\nagent_secret: {SECRET}\n")
    config.chmod(0o600)
    with pytest.raises(grepvine.ConfigurationError, match="not both"):
        grepvine.Client.from_config(config)
    config.chmod(0o644)
    with pytest.raises(grepvine.ConfigurationError, match="chmod 600"):
        grepvine.Client.from_config(config)
