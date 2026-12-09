"""The agent token over real connections, where httpx.MockTransport hides what matters: a
refusal must free its connection before the exchange takes one, content that can be read only
once must not be sent again, and a token answer cut off is a transport error."""

from __future__ import annotations

import json
import threading
from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest

import grepvine
from tests.test_proxy import INDEX

pytestmark = pytest.mark.anyio
SECRET = "gvs_0123456789abcdefghij"
PATH = "/v1/organizations/acme/indexes/docs"


class Service(ThreadingHTTPServer):
    """Exchanges SECRET for numbered tokens and answers index requests, refusing the tokens in
    ``refuse``. With ``cut_off``, the next token answer breaks off mid-body."""

    def __init__(self) -> None:
        self.tokens = 0
        self.refuse: set[str] = set()
        self.cut_off = False
        self.posts = 0
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self, status: int, body: dict[str, Any]) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def token(self) -> None:
                self.rfile.read(int(self.headers["Content-Length"]))
                if service.cut_off:
                    service.cut_off = False
                    self.send_response(200)
                    self.send_header("Content-Length", "200")
                    self.end_headers()
                    self.wfile.write(b'{"access_')
                    self.close_connection = True
                    return
                service.tokens += 1
                self.answer(200, {"access_token": f"gvt_{service.tokens}", "expires_in": 900})

            def data(self) -> None:
                if self.headers.get("Authorization") in service.refuse:
                    self.answer(401, {"code": "unauthenticated", "reason": "r", "error": "no"})
                else:
                    self.answer(200, INDEX)

            def do_GET(self) -> None:
                self.data()

            def do_POST(self) -> None:
                if self.path == "/oauth/token":
                    return self.token()
                service.posts += 1
                if self.headers.get("Transfer-Encoding") == "chunked":
                    while (size := int(self.rfile.readline(), 16)) > 0:
                        self.rfile.read(size + 2)
                    self.rfile.readline()
                self.data()

            def log_message(self, *_: Any) -> None:
                pass

        super().__init__(("127.0.0.1", 0), Handler)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


@pytest.fixture
def service() -> Iterator[Service]:
    server = Service()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def client(kind: str, service: Service, **options: Any) -> Any:
    limits = httpx.Limits(max_connections=1)
    if kind == "sync":
        transport: Any = httpx.HTTPTransport(limits=limits)
        return grepvine.Client(
            agent_secret=SECRET,
            endpoint=service.url,
            trust_env=False,
            timeout=2.0,
            transport=transport,
            **options,
        )
    transport = httpx.AsyncHTTPTransport(limits=limits)
    return grepvine.AsyncClient(
        agent_secret=SECRET,
        endpoint=service.url,
        trust_env=False,
        timeout=2.0,
        transport=transport,
        **options,
    )


async def call(value: Any) -> Any:
    return await value if hasattr(value, "__await__") else value


@pytest.fixture(params=["sync", "async"])
def kind(request: pytest.FixtureRequest) -> str:
    return str(request.param)


async def test_a_refusal_frees_its_connection_before_the_exchange(
    kind: str, service: Service
) -> None:
    # One connection: the refused answer must be read before the exchange can be sent.
    c = client(kind, service)
    try:
        await call(c.indexes.get("acme", "docs"))
        service.refuse.add("Bearer gvt_1")
        index = await call(c.indexes.get("acme", "docs"))
    finally:
        await call(c.aclose() if kind == "async" else c.close())
    assert index.name == "docs"
    assert service.tokens == 2


async def test_content_read_once_is_not_sent_again_after_a_refusal(
    kind: str, service: Service
) -> None:
    def chunks() -> Iterator[bytes]:
        yield b"once"

    async def achunks() -> AsyncIterator[bytes]:
        yield b"once"

    c = client(kind, service)
    try:
        await call(c.indexes.get("acme", "docs"))
        service.refuse.add("Bearer gvt_1")
        content = chunks() if kind == "sync" else achunks()
        with pytest.raises(grepvine.AuthenticationError):
            await call(c.http.post(PATH, content=content))
    finally:
        await call(c.aclose() if kind == "async" else c.close())
    assert service.posts == 1


async def test_a_token_answer_cut_off_is_a_transport_error(kind: str, service: Service) -> None:
    service.cut_off = True
    c = client(kind, service, retry=grepvine.RetryPolicy(max_attempts=1))
    try:
        with pytest.raises(grepvine.TransportError, match="token answer could not be read"):
            await call(c.indexes.get("acme", "docs"))
    finally:
        await call(c.aclose() if kind == "async" else c.close())


async def test_a_streamed_answer_is_left_unread_for_the_caller(kind: str, service: Service) -> None:
    c = client(kind, service)
    try:
        if kind == "sync":
            with c.http.stream("GET", PATH) as response:
                assert response.status_code == 200
                assert not response.is_stream_consumed
        else:
            async with c.http.stream("GET", PATH) as response:
                assert response.status_code == 200
                assert not response.is_stream_consumed
    finally:
        await call(c.aclose() if kind == "async" else c.close())
