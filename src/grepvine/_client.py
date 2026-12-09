"""The synchronous and asynchronous clients."""

from __future__ import annotations

import asyncio
import math
import os
import threading
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
from importlib.metadata import version
from typing import Any, Final, Self

import httpx
from httpx._utils import get_environment_proxies

from grepvine import _retry
from grepvine._config import Settings, environment, read_file, resolve
from grepvine._generated.api.resources import _GeneratedAsyncClient, _GeneratedClient
from grepvine._generated.client import Client as _Connection
from grepvine._helpers import (
    AsyncDeviceLogin,
    AsyncDocuments,
    AsyncIndexes,
    DeviceLogin,
    Documents,
    Indexes,
)
from grepvine._index import AsyncIndexClient, IndexClient
from grepvine._retry import AsyncRetryTransport, RetryPolicy, RetryTransport
from grepvine.errors import APIError, ConfigurationError, TransportError, map_error

DEFAULT_TIMEOUT: Final = 60.0
# An agent token is renewed this many seconds before it expires.
RENEW_BEFORE: Final = 180.0
# Marks a request signed with the agent token: only those are signed again before each attempt
# and sent once more after a refusal. A request sent with its own ``auth`` keeps it.
_SIGNED: Final = "grepvine_agent_token"
__all__ = ["AsyncClient", "Client", "default_client", "index", "set_default_client"]


def _options(
    api_key: str | None, endpoint: str, timeout: float | httpx.Timeout | None
) -> dict[str, Any]:
    url = endpoint.rstrip("/")
    if not url.startswith(("https://", "http://")):
        raise ConfigurationError(f"the endpoint must be an http or https URL, not {endpoint!r}")
    headers = {"User-Agent": f"grepvine-python/{version('grepvine')} httpx/{httpx.__version__}"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return {
        "base_url": url if url.endswith("/v1") else f"{url}/v1",
        "headers": headers,
        "timeout": timeout,
    }


class _AgentToken(httpx.Auth):
    """Sends requests with a token exchanged for an agent secret, exchanged again shortly
    before it expires, or after the service refused it. The secret goes only to the token
    endpoint, and only one exchange runs at a time per client.

    The token is checked before every attempt to send a request, not only when the request is
    made: a retry can follow minutes of waiting, after a 429 or a failed attempt, and must not
    go out with a token that expired meanwhile (see `renew`). A request whose token the
    service refuses is sent once more with a new token, unless its content cannot be read
    again (see `refused`).

    The auth flow only marks requests to the service; the retrying transport signs each
    attempt and makes every exchange, which never follows a redirect. A token that is not due
    is used without taking the lock. Requests that find it due wait for one exchange, which has
    the client's timeout like any other request."""

    def __init__(
        self,
        secret: str,
        base_url: str,
        headers: dict[str, str],
        timeout: float | httpx.Timeout | None,
    ) -> None:
        self._secret = secret
        self._url = base_url.removesuffix("/v1") + "/oauth/token"
        self._origin = self._origin_of(httpx.Request("GET", base_url))
        self._headers = headers
        self._timeout = httpx.Timeout(timeout).as_dict()
        # The token and when to renew it, replaced together so that a read without the lock
        # never pairs one token with another's renewal time.
        self._current: tuple[str, float] = ("", 0.0)
        # The headers of the latest tokens, and of a request marked before the first exchange:
        # a request carrying another header carries a caller's own credentials.
        self._issued: list[str] = ["Bearer "]
        # One exchange at a time: held while it runs.
        self._lock = threading.Lock()
        self._async_lock = asyncio.Lock()
        # Guards _current and _issued, never across a request, so a refusal never waits for an
        # exchange while it holds its connection.
        self._state = threading.Lock()

    @staticmethod
    def _origin_of(request: httpx.Request) -> httpx.URL:
        return request.url.copy_with(path="/", query=None, fragment=None)

    def owns(self, request: httpx.Request) -> bool:
        """Whether ``request``, as it enters the transport, was signed by this client and goes
        to the service with one of its tokens. A redirect to another origin keeps the mark but
        loses the header, and a request sent again with its own ``auth`` keeps the mark but
        carries other credentials: neither is ours, so the token never leaves the service's
        origin. The transport asks once per request, and then signs every attempt of a request
        that is ours, however many tokens later."""
        return (
            bool(request.extensions.get(_SIGNED))
            and request.headers.get("authorization") in self._issued
            and self._origin_of(request) == self._origin
        )

    def _fresh(self) -> str | None:
        """The current token, or None when it is due for renewal."""
        token, renew_at = self._current
        return token if _retry.monotonic() < renew_at else None

    def refused(self, request: httpx.Request) -> bool:
        """The service refused the token ``request`` carries: drop it, unless another request
        already replaced it, so that concurrent refusals lead to one exchange. A request with
        other credentials carries no token of ours and drops nothing. Returns whether the
        refused token was the current one."""
        bearer = request.headers.get("authorization")
        with self._state:
            token, _ = self._current
            if not token or bearer != f"Bearer {token}":
                return False
            self._current = (token, 0.0)
            return True

    def _exchange(self) -> httpx.Request:
        form = {"grant_type": "client_credentials", "client_secret": self._secret}
        return httpx.Request(
            "POST",
            self._url,
            data=form,
            headers=self._headers,
            extensions={"timeout": self._timeout, _retry.EXCHANGE: True},
        )

    def _keep(self, answer: httpx.Response) -> str:
        """Keep the token of a successful exchange, and return it."""
        try:
            body = answer.json()
        except ValueError:
            body = None
        body = body if isinstance(body, dict) else {}
        token, expires_in = body.get("access_token"), body.get("expires_in")
        lifetime = math.nan
        if isinstance(expires_in, int | float) and not isinstance(expires_in, bool):
            lifetime = float(expires_in)
        if not isinstance(token, str) or not token or not 0 < lifetime < math.inf:
            raise APIError(
                status_code=answer.status_code,
                code="invalid_token_response",
                reason="http",
                message="the token answer has no access_token or a valid expires_in; retry",
                request_id=answer.headers.get("x-request-id") or None,
            )
        # Renewed once less than RENEW_BEFORE seconds are left, or half the lifetime of a token
        # shorter than twice that: each attempt then leaves with time to spare.
        renew_at = _retry.monotonic() + max(lifetime - RENEW_BEFORE, lifetime / 2)
        with self._state:
            # Known as ours before it is used: _mark and owns read without the lock.
            self._issued = [*self._issued[-7:], f"Bearer {token}"]
            self._current = (token, renew_at)
        return token

    def renew(
        self, request: httpx.Request, send: Callable[[httpx.Request], httpx.Response]
    ) -> None:
        """Before an attempt to send a request this client owns: exchange the secret again with
        ``send`` when the token is due for renewal, and sign the request with the current token."""
        if (token := self._fresh()) is None:
            with self._lock:
                if (token := self._fresh()) is None:
                    answer = send(self._exchange())
                    try:
                        answer.read()
                    except httpx.TransportError as exc:
                        raise _unread(exc) from exc
                    token = self._keep(_exchanged(answer))
        request.headers["Authorization"] = f"Bearer {token}"

    async def arenew(
        self, request: httpx.Request, send: Callable[[httpx.Request], Awaitable[httpx.Response]]
    ) -> None:
        """`renew` for the asynchronous client."""
        if (token := self._fresh()) is None:
            async with self._async_lock:
                if (token := self._fresh()) is None:
                    answer = await send(self._exchange())
                    try:
                        await answer.aread()
                    except httpx.TransportError as exc:
                        raise _unread(exc) from exc
                    token = self._keep(_exchanged(answer))
        request.headers["Authorization"] = f"Bearer {token}"

    def _mark(self, request: httpx.Request) -> None:
        """Mark a request to the service to be signed with the agent token. The transport signs
        it before each attempt and makes any exchange itself, never following a redirect, so
        the secret goes only to the token endpoint. A request to another origin is left as is."""
        if self._origin_of(request) != self._origin:
            return
        token, _ = self._current
        request.headers["Authorization"] = f"Bearer {token}"
        request.extensions[_SIGNED] = True

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        self._mark(request)
        yield request

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        self._mark(request)
        yield request


def _exchanged(answer: httpx.Response) -> httpx.Response:
    """The token endpoint's answer to an exchange, or its error."""
    if answer.status_code >= 400:
        raise map_error(answer)
    return answer


def _unread(exc: httpx.TransportError) -> TransportError:
    """A token answer whose body could not be read, such as one cut off."""
    return TransportError(f"the token answer could not be read: {exc}", cause=exc)


def _auth(settings: Settings, options: dict[str, Any]) -> _AgentToken | None:
    if not settings.agent_secret:
        return None
    return _AgentToken(
        settings.agent_secret, options["base_url"], dict(options["headers"]), options["timeout"]
    )


def _network(
    sync: bool, transport: Any, retry: RetryPolicy | None, auth: _AgentToken | None
) -> dict[str, Any]:
    """The httpx client's transports, each wrapped in the client's retries. With an agent
    secret, each attempt first renews the token if it is due and signs the request again, and
    a refused token is renewed and the request sent once more.

    A given transport is used as it is. Otherwise requests go direct, or through the proxy
    that ``HTTP_PROXY``, ``HTTPS_PROXY`` or ``ALL_PROXY`` names, except to ``NO_PROXY`` hosts:
    httpx applies those variables only to transports it builds itself, and the client builds
    its own so that it can retry.
    """
    policy = retry or RetryPolicy()

    def wrap(inner: Any) -> Any:
        if sync:
            return RetryTransport(inner, policy, auth)
        return AsyncRetryTransport(inner, policy, auth)

    if transport is not None:
        return {"transport": wrap(transport)}
    make: Any = httpx.HTTPTransport if sync else httpx.AsyncHTTPTransport
    # A pattern without a proxy (from NO_PROXY) falls back to the direct transport.
    mounts = {
        pattern: url and wrap(make(proxy=url)) for pattern, url in get_environment_proxies().items()
    }
    return {"transport": wrap(make()), "mounts": mounts}


def _qualify(settings: Settings, name: str) -> str:
    if "/" in name:
        return name
    if not settings.organization:
        raise ConfigurationError(
            f"name the index as 'organization/{name}', or set a default organization"
        )
    return f"{settings.organization}/{name}"


def _session(http: httpx.Client | httpx.AsyncClient, response: httpx.Response) -> None:
    """Send the CSRF token a sign-in issued with every later request; httpx keeps the cookie.
    An agent token refused again, or on content that could not be sent again, is exchanged
    again on the next request."""
    if token := response.headers.get("x-csrf-token"):
        http.headers["X-Csrf-Token"] = token
    if response.status_code == 401 and isinstance(http.auth, _AgentToken):
        http.auth.refused(response.request)


class Client(_GeneratedClient):
    """A client of the Grepvine API.

    ``Client()`` with no arguments is configured like ``gv``: each of
    ``api_key``, ``agent_secret``, ``endpoint`` and ``organization`` is taken
    from its argument, else from its environment variable
    (``GREPVINE_API_KEY``, ``GREPVINE_AGENT_SECRET``, ``GREPVINE_API_ENDPOINT``,
    ``GREPVINE_ORGANIZATION``), else from the configuration file
    (``$GREPVINE_CONFIG``, else ``~/.grepvine/config.yaml`` when it exists),
    else from its default. The API key and the agent secret both come from the
    first of those sources that sets either; a source that sets both is an
    error. `from_env` and `from_config` make
    a client from one of those sources alone. Clients configured differently
    can be used side by side.

    Args:
        api_key: The API key sent as a bearer token. Without one, only the
            methods that need no credentials work, such as ``account.login``
            and ``device_login.authorize``; after ``account.login`` the
            client uses the signed-in session.
        agent_secret: An agent secret (``gvs_...``), for working as an agent
            alone instead of with an API key. The client exchanges it for a
            short-lived token, renews the token before it expires, and sends
            only the token with requests.
        endpoint: The service URL, with or without ``/v1``. Default:
            ``https://api.grepvine.ai``.
        organization: The organization of an index named without one, as in
            ``client.index("support")``.
        trust_env: Whether to read the ``GREPVINE_*`` variables and the
            configuration file. With ``False``, the client's settings come
            only from its arguments and the defaults. Unlike httpx's option of
            the same name, it does not change how the client connects: proxy
            and certificate variables always apply.
        timeout: Seconds, or an ``httpx.Timeout``, for each request.
        retry: How requests are retried; see `RetryPolicy`.
        transport: The ``httpx`` transport requests go through, for example
            an ``httpx.MockTransport`` in tests, or
            ``httpx.HTTPTransport(proxy=...)`` for a proxy named in code. It is
            used instead of the proxy variables, and requests through it are
            still retried.

    Use it as a context manager, or call `close`, to release its connections.
    `http` is the ``httpx.Client`` it sends requests with.
    """

    indexes: Indexes
    documents: Documents
    device_login: DeviceLogin

    def __init__(
        self,
        *,
        api_key: str | None = None,
        endpoint: str | None = None,
        organization: str | None = None,
        agent_secret: str | None = None,
        trust_env: bool = True,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        retry: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = resolve(
            endpoint=endpoint,
            api_key=api_key,
            organization=organization,
            agent_secret=agent_secret,
            trust_env=trust_env,
        )
        options = _options(self.settings.api_key, self.settings.endpoint, timeout)
        auth = _auth(self.settings, options)
        self.http = httpx.Client(
            **options,
            **_network(True, transport, retry, auth),
            auth=auth,
            event_hooks={"response": [self._on_response]},
        )
        connection = _Connection(base_url=options["base_url"]).set_httpx_client(self.http)
        super().__init__(connection)
        self.indexes = Indexes(connection)
        self.documents = Documents(connection)
        self.device_login = DeviceLogin(connection)
        self._connection = connection

    @classmethod
    def from_env(
        cls,
        *,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        retry: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> Self:
        """A client whose settings come only from ``GREPVINE_API_KEY``, ``GREPVINE_AGENT_SECRET``,
        ``GREPVINE_API_ENDPOINT`` and ``GREPVINE_ORGANIZATION``; no configuration file is read.
        A variable that is not set leaves its setting at its default."""
        return cls(
            **environment(), trust_env=False, timeout=timeout, retry=retry, transport=transport
        )

    @classmethod
    def from_config(
        cls,
        path: str | os.PathLike[str],
        *,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        retry: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> Self:
        """A client whose settings come only from the configuration file at ``path``, in the
        format ``gv`` writes (``~`` is expanded); no ``GREPVINE_*`` variable is read.

        Raises:
            grepvine.ConfigurationError: The file does not exist, other users can read it,
                it is not a mapping of settings, or it sets both an API key and an agent secret.
        """
        return cls(
            **read_file(path), trust_env=False, timeout=timeout, retry=retry, transport=transport
        )

    def index(self, name: str) -> IndexClient:
        """The index ``organization/index``, or ``index`` in the default organization.

        Making it sends no request.
        """
        return IndexClient(self._connection, _qualify(self.settings, name), self.documents)

    def _on_response(self, response: httpx.Response) -> None:
        _session(self.http, response)
        if response.status_code >= 400:
            response.read()
            raise map_error(response)

    def close(self) -> None:
        """Close the client's connections."""
        self.http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class AsyncClient(_GeneratedAsyncClient):
    """An asynchronous client of the Grepvine API.

    It takes the same arguments as `Client`, with an
    ``httpx.AsyncBaseTransport`` as ``transport``, and its methods are
    coroutines. Use it with ``async with``, or call `aclose`.
    """

    indexes: AsyncIndexes
    documents: AsyncDocuments
    device_login: AsyncDeviceLogin

    def __init__(
        self,
        *,
        api_key: str | None = None,
        endpoint: str | None = None,
        organization: str | None = None,
        agent_secret: str | None = None,
        trust_env: bool = True,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        retry: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = resolve(
            endpoint=endpoint,
            api_key=api_key,
            organization=organization,
            agent_secret=agent_secret,
            trust_env=trust_env,
        )
        options = _options(self.settings.api_key, self.settings.endpoint, timeout)
        auth = _auth(self.settings, options)
        self.http = httpx.AsyncClient(
            **options,
            **_network(False, transport, retry, auth),
            auth=auth,
            event_hooks={"response": [self._on_response]},
        )
        connection = _Connection(base_url=options["base_url"]).set_async_httpx_client(self.http)
        super().__init__(connection)
        self.indexes = AsyncIndexes(connection)
        self.documents = AsyncDocuments(connection)
        self.device_login = AsyncDeviceLogin(connection)
        self._connection = connection

    @classmethod
    def from_env(
        cls,
        *,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        retry: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> Self:
        """A client whose settings come only from ``GREPVINE_API_KEY``, ``GREPVINE_AGENT_SECRET``,
        ``GREPVINE_API_ENDPOINT`` and ``GREPVINE_ORGANIZATION``; no configuration file is read.
        A variable that is not set leaves its setting at its default."""
        return cls(
            **environment(), trust_env=False, timeout=timeout, retry=retry, transport=transport
        )

    @classmethod
    def from_config(
        cls,
        path: str | os.PathLike[str],
        *,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        retry: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> Self:
        """A client whose settings come only from the configuration file at ``path``, in the
        format ``gv`` writes (``~`` is expanded); no ``GREPVINE_*`` variable is read.

        Raises:
            grepvine.ConfigurationError: The file does not exist, other users can read it,
                it is not a mapping of settings, or it sets both an API key and an agent secret.
        """
        return cls(
            **read_file(path), trust_env=False, timeout=timeout, retry=retry, transport=transport
        )

    def index(self, name: str) -> AsyncIndexClient:
        """The index ``organization/index``, or ``index`` in the default organization.

        Making it sends no request.
        """
        return AsyncIndexClient(self._connection, _qualify(self.settings, name), self.documents)

    async def _on_response(self, response: httpx.Response) -> None:
        _session(self.http, response)
        if response.status_code >= 400:
            await response.aread()
            raise map_error(response)

    async def aclose(self) -> None:
        """Close the client's connections."""
        await self.http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()


_default: Client | None = None


def default_client() -> Client:
    """The client that `index` uses: ``Client()``, created on first use."""
    global _default
    if _default is None:
        _default = Client()
    return _default


def set_default_client(client: Client | None) -> None:
    """Make ``client`` the one `index` uses; ``None`` creates a new one on next use."""
    global _default
    _default = client


def index(name: str) -> IndexClient:
    """The index ``name`` of the default client; see `Client.index`."""
    return default_client().index(name)
