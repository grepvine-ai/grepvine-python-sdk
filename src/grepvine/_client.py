"""The synchronous and asynchronous clients."""

from __future__ import annotations

import asyncio
import logging
import math
import os
import threading
from collections.abc import AsyncGenerator, Generator
from importlib.metadata import version
from typing import Any, Final, Self

import httpx
from httpx._client import USE_CLIENT_DEFAULT, UseClientDefault
from httpx._types import AuthTypes
from httpx._utils import get_environment_proxies

from grepvine import _retry
from grepvine._config import Settings, environment, read_file, resolve
from grepvine._generated.api.resources import _GeneratedAsyncClient, _GeneratedClient
from grepvine._generated.client import Client as _Connection
from grepvine._helpers import (
    AsyncDeviceLogin,
    AsyncDocuments,
    AsyncIndexes,
    AsyncSearch,
    DeviceLogin,
    Documents,
    Indexes,
    Search,
)
from grepvine._index import AsyncIndexClient, IndexClient
from grepvine._retry import RetryPolicy
from grepvine.errors import APIError, ConfigurationError, TransportError, map_error

DEFAULT_TIMEOUT: Final = 60.0
# An agent token is renewed this many seconds before it expires.
RENEW_BEFORE: Final = 180.0
# A failed renewal leaves the current token in use while more than this many seconds of its
# lifetime are left (EARLY_GRACE less after an early renewal); with less, the request could
# outlive it, so the failure is raised.
KEEP_ON_FAILURE: Final = 60.0
# After this many renewals in a row failed, the current token is used without trying again
# until it can no longer be kept, so that an outage of the token endpoint does not make every
# request wait for an exchange that fails.
RENEWAL_TRIES: Final = 2
# An early renewal's timeouts end where the token can no longer be kept, so its failure can
# come a little later: the token is still kept then, while this much of the floor is left.
EARLY_GRACE: Final = KEEP_ON_FAILURE / 2
_log = logging.getLogger("grepvine")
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


class _HTTP(httpx.Client):
    """The client's ``httpx.Client``: ``send`` retries a request as its ``RetryPolicy`` says and
    raises the SDK's error for an error answer. Every attempt goes through ``send`` of httpx, so
    authentication runs again for it: an agent token is checked, renewed if due, and set on
    each attempt as it is sent. Redirects are followed one hop at a time, and a failed hop is
    retried on its own: a write already answered with a redirect is never sent again."""

    def __init__(self, *, retry: RetryPolicy, **options: Any) -> None:
        super().__init__(**options)
        self._policy = retry

    def send(
        self,
        request: httpx.Request,
        *,
        stream: bool = False,
        auth: AuthTypes | UseClientDefault | None = USE_CLIENT_DEFAULT,
        follow_redirects: bool | UseClientDefault = USE_CLIENT_DEFAULT,
    ) -> httpx.Response:
        follow = _follows(self, follow_redirects)
        history: list[httpx.Response] = []
        origin = _origin_of(request.url)
        signed = _agent_signs(self, auth, request)
        stayed = True
        while True:
            response = self._hop(request, auth)
            if not follow or response.next_request is None:
                if response.next_request is not None:
                    _redirect(
                        response.next_request,
                        signed,
                        stayed and _origin_of(response.next_request.url) == origin,
                    )
                response.history = history
                return _finish(response, stream)
            try:
                response.read()
            except httpx.TransportError as exc:
                response.close()
                raise _cut_off(exc) from exc
            except BaseException:
                response.close()
                raise
            response.history = list(history)
            history.append(response)
            if len(history) > self.max_redirects:
                raise httpx.TooManyRedirects("Exceeded maximum allowed redirects.", request=request)
            request = response.next_request
            stayed = _redirect(request, signed, stayed and _origin_of(request.url) == origin)
            auth = _redirected_auth(self, auth, stayed)

    def _hop(
        self, request: httpx.Request, auth: AuthTypes | UseClientDefault | None
    ) -> httpx.Response:
        """One request without following a redirect, retried."""
        attempts = _retry._Attempts(self._policy, request)
        while True:
            _retry.rewind(request)
            request.extensions[_retry.SENT_AT] = _retry.monotonic()
            try:
                response = super().send(request, stream=True, auth=auth, follow_redirects=False)
            except httpx.TransportError as exc:
                if not _retry.from_transport(exc):
                    raise
                delay = attempts.after_failure(exc)
            else:
                if (delay_or_none := attempts.after_response(response)) is None:
                    return response
                delay = delay_or_none
                response.close()
            _retry.sleep(delay)


class _AsyncHTTP(httpx.AsyncClient):
    """`_HTTP` for the asynchronous client."""

    def __init__(self, *, retry: RetryPolicy, **options: Any) -> None:
        super().__init__(**options)
        self._policy = retry

    async def send(
        self,
        request: httpx.Request,
        *,
        stream: bool = False,
        auth: AuthTypes | UseClientDefault | None = USE_CLIENT_DEFAULT,
        follow_redirects: bool | UseClientDefault = USE_CLIENT_DEFAULT,
    ) -> httpx.Response:
        follow = _follows(self, follow_redirects)
        history: list[httpx.Response] = []
        origin = _origin_of(request.url)
        signed = _agent_signs(self, auth, request)
        stayed = True
        while True:
            response = await self._hop(request, auth)
            if not follow or response.next_request is None:
                if response.next_request is not None:
                    _redirect(
                        response.next_request,
                        signed,
                        stayed and _origin_of(response.next_request.url) == origin,
                    )
                response.history = history
                return await _afinish(response, stream)
            try:
                await response.aread()
            except httpx.TransportError as exc:
                await response.aclose()
                raise _cut_off(exc) from exc
            except BaseException:
                await response.aclose()
                raise
            response.history = list(history)
            history.append(response)
            if len(history) > self.max_redirects:
                raise httpx.TooManyRedirects("Exceeded maximum allowed redirects.", request=request)
            request = response.next_request
            stayed = _redirect(request, signed, stayed and _origin_of(request.url) == origin)
            auth = _redirected_auth(self, auth, stayed)

    async def _hop(
        self, request: httpx.Request, auth: AuthTypes | UseClientDefault | None
    ) -> httpx.Response:
        """One request without following a redirect, retried."""
        attempts = _retry._Attempts(self._policy, request)
        while True:
            _retry.rewind(request)
            request.extensions[_retry.SENT_AT] = _retry.monotonic()
            try:
                response = await super().send(
                    request, stream=True, auth=auth, follow_redirects=False
                )
            except httpx.TransportError as exc:
                if not _retry.from_transport(exc):
                    raise
                delay = attempts.after_failure(exc)
            else:
                if (delay_or_none := attempts.after_response(response)) is None:
                    return response
                delay = delay_or_none
                await response.aclose()
            await _retry.async_sleep(delay)


def _follows(
    client: httpx.Client | httpx.AsyncClient, follow_redirects: bool | UseClientDefault
) -> bool:
    if isinstance(follow_redirects, UseClientDefault):
        return client.follow_redirects
    return follow_redirects


def _agent_signs(
    client: httpx.Client | httpx.AsyncClient,
    auth: AuthTypes | UseClientDefault | None,
    request: httpx.Request | None = None,
) -> bool:
    """Whether the agent token signs a request sent with ``auth``, and ``request`` if given."""
    if not isinstance(auth, UseClientDefault) or not isinstance(client.auth, _AgentToken):
        return False
    return request is None or client.auth._at_service(request)


def _redirect(request: httpx.Request, signed: bool, stayed: bool) -> bool:
    """Prepare a redirect's next hop of a chain whose first request the agent token
    ``signed`` or not; whether the chain has stayed on its first origin. httpx keeps the
    Authorization header on an upgrade from http to https of the same host, but a hop that
    leaves the origin is never signed again, so the agent token it would carry is dropped: it
    could expire or be refused with no renewal. A caller's own header is left to httpx."""
    if not stayed and signed:
        request.headers.pop("Authorization", None)
    return stayed


def _redirected_auth(
    client: httpx.Client | httpx.AsyncClient,
    auth: AuthTypes | UseClientDefault | None,
    stayed: bool,
) -> AuthTypes | UseClientDefault | None:
    """The authentication of a redirect's next hop. As in httpx, only the first request is
    authenticated, and the redirect drops the Authorization header on a change of origin; a
    user name and password in the redirect's URL are not used. The agent token signs each hop
    too, so that a retried hop carries a token still good when it is sent, but only while the
    whole chain has stayed on the service's origin: a hop that comes back from another host is
    not signed."""
    if stayed and _agent_signs(client, auth):
        return auth
    return httpx.Auth()


class _Marking(httpx.BaseTransport):
    """Marks the errors of the transport it wraps, so that ``send`` retries those only."""

    def __init__(self, inner: httpx.BaseTransport) -> None:
        self._inner = inner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return self._inner.handle_request(request)
        except httpx.TransportError as exc:
            _retry.mark_transport_error(exc)
            raise

    def close(self) -> None:
        self._inner.close()


class _AsyncMarking(httpx.AsyncBaseTransport):
    """`_Marking` for the asynchronous client."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return await self._inner.handle_async_request(request)
        except httpx.TransportError as exc:
            _retry.mark_transport_error(exc)
            raise

    async def aclose(self) -> None:
        await self._inner.aclose()


def _finish(response: httpx.Response, stream: bool) -> httpx.Response:
    """The final answer: raised as the SDK's error when it is one, else read unless streamed."""
    try:
        if response.status_code >= 400:
            response.read()
            raise map_error(response)
        if not stream:
            response.read()
    except BaseException:
        response.close()
        raise
    return response


async def _afinish(response: httpx.Response, stream: bool) -> httpx.Response:
    """`_finish` for the asynchronous client."""
    try:
        if response.status_code >= 400:
            await response.aread()
            raise map_error(response)
        if not stream:
            await response.aread()
    except BaseException:
        await response.aclose()
        raise
    return response


class _AgentToken(httpx.Auth):
    """Signs requests to the service with a token exchanged for an agent secret.

    The client's ``send`` runs this flow for every attempt of a request, retries included, so
    each attempt carries a token that is still good when it is sent. The token is renewed when
    less than RENEW_BEFORE seconds of it are left, by one exchange that requests needing it
    wait for. The exchange goes through the same client, with its timeout and retries, without
    authentication and without following a redirect, so the secret goes only to the token
    endpoint. Requests to another host are not signed, and httpx drops the token from a
    redirect to one, so the token goes only to the service. A request sent with its own
    ``auth`` does not run this flow and keeps its credentials.

    When the service refuses the token, it is dropped, unless another request already replaced
    it, and the request is sent once more with a new one, unless its content cannot be sent
    again. A refusal of a token another request already replaced costs no exchange and earns
    one more resend on top."""

    def __init__(
        self,
        secret: str,
        base_url: str,
        headers: dict[str, str],
        timeout: float | httpx.Timeout | None,
    ) -> None:
        self._secret = secret
        self._url = base_url.removesuffix("/v1") + "/oauth/token"
        self._origin = _origin_of(httpx.URL(base_url))
        self._headers = headers
        self._timeout = httpx.Timeout(timeout).as_dict()
        # The client the exchange goes through: set by the client that uses this, which is
        # an httpx.Client for sync_auth_flow and an httpx.AsyncClient for async_auth_flow.
        self.http: Any = None
        # The token, when to renew it, and until when to keep it if renewing fails: replaced
        # together, so that a read without the lock never pairs one token with another's times.
        self._current: tuple[str, float, float] = ("", 0.0, 0.0)
        # One exchange at a time: held while it runs.
        self._lock = threading.Lock()
        # The error of the last exchange that failed, and whether it was a single attempt:
        # requests that waited for that exchange share its outcome, instead of each repeating
        # the exchange in turn.
        self._failed: tuple[Exception, bool] | None = None
        # Renewals that failed in a row, since the last exchange that succeeded.
        self._failures = 0
        self._async_lock = asyncio.Lock()
        # Guards _current, never across a request.
        self._state = threading.Lock()

    def _at_service(self, request: httpx.Request) -> bool:
        return _origin_of(request.url) == self._origin

    def _fresh(self) -> str | None:
        """The token to send without an exchange, or None when it is due for renewal: the
        current one before it is due, or once RENEWAL_TRIES renewals in a row failed, while
        it can be kept."""
        token, renew_at, keep_until = self._current
        now = _retry.monotonic()
        if now < renew_at or (self._failures >= RENEWAL_TRIES and now < keep_until):
            return token
        return None

    def _kept(self, grace: float = 0.0) -> str | None:
        """The current token while it can be kept after a failed renewal: more than
        KEEP_ON_FAILURE seconds of its lifetime are left, or ``grace`` seconds less, and the
        service has not refused it."""
        token, _, keep_until = self._current
        if keep_until and _retry.monotonic() < keep_until + grace:
            return token
        return None

    def _after_wait(self, failed: tuple[Exception, bool] | None) -> str | None:
        """The outcome of an exchange that failed while this request waited for it, or None
        when there was none or this request must exchange itself. The current token while
        it can be kept; the error of a full exchange; or, after an early renewal failed and
        the token can no longer be kept, None for a full exchange."""
        if self._failed is None or self._failed is failed:
            return None
        error, single = self._failed
        if (kept := self._kept(EARLY_GRACE if single else 0.0)) is not None:
            return kept
        if not single:
            raise error
        return None

    def _after_failure(self, error: Exception, single: bool) -> str | None:
        """The token after an exchange failed with ``error``: the current one while it can be
        kept, as botocore keeps credentials whose refresh failed in its advisory window; None
        when an early renewal failed and the token can no longer be kept, for a full exchange
        now; otherwise raise ``error``. The next request that finds the token due exchanges
        again."""
        self._failed = (error, single)
        self._failures += 1
        if (kept := self._kept(EARLY_GRACE if single else 0.0)) is not None:
            # The failure is handled here, by going on with the current token: this is the
            # only record that renewing it failed.
            _log.warning("agent token renewal failed; using the current token", exc_info=error)
            return kept
        if not single:
            raise error
        return None

    def _drop(self, token: str) -> bool:
        """Drop a refused token, unless another request already replaced it, so that
        concurrent refusals lead to one exchange; whether it was the current one."""
        with self._state:
            if self._current[0] != token:
                return False
            self._current = (token, 0.0, 0.0)  # due, and never kept after a failed renewal
            return True

    def _left(self) -> float | None:
        """Seconds the current token can still be kept, or None when it cannot."""
        left = self._current[2] - _retry.monotonic()
        return left if self._current[2] and left > 0 else None

    def _exchange(self, left: float | None) -> httpx.Request:
        """The exchange's request. One made while the current token can be kept for ``left``
        seconds is one attempt, with no wait after a 429 and each timeout cut to ``left``; one
        with ``left`` None is retried like any other request."""
        form = {"grant_type": "client_credentials", "client_secret": self._secret}
        extensions: dict[str, Any] = {"timeout": self._timeout}
        if left is not None:
            extensions = {
                "timeout": {
                    k: left if v is None else min(v, left) for k, v in self._timeout.items()
                },
                _retry.SINGLE: True,
            }
        return httpx.Request(
            "POST", self._url, data=form, headers=self._headers, extensions=extensions
        )

    def _keep(self, answer: httpx.Response, sent: float) -> str:
        """Keep the token of a successful exchange whose answered attempt was sent at
        ``sent``, and return it. Its lifetime is counted from that send, so that neither a
        slow answer nor earlier attempts and pauses shift its times from the service's."""
        try:
            body = answer.json()
        except ValueError:
            body = None
        body = body if isinstance(body, dict) else {}
        token, expires_in = body.get("access_token"), body.get("expires_in")
        lifetime = math.nan
        if isinstance(expires_in, int | float) and not isinstance(expires_in, bool):
            try:
                lifetime = float(expires_in)
            except OverflowError:
                lifetime = math.nan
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
        renew_at = sent + max(lifetime - RENEW_BEFORE, lifetime / 2)
        with self._state:
            self._current = (token, renew_at, sent + lifetime - KEEP_ON_FAILURE)
        self._failures = 0
        self._failed = None
        return token

    def _token(self) -> str:
        """The current token, exchanged again first when it is due."""
        if (token := self._fresh()) is None:
            failed = self._failed
            with self._lock:
                if (token := self._fresh()) is None and (token := self._after_wait(failed)) is None:
                    left = self._left()
                    while True:
                        single = left is not None
                        exchange = self._exchange(left)
                        try:
                            try:
                                answer = self.http.send(exchange, auth=None, follow_redirects=False)
                            except httpx.TransportError as exc:
                                raise _unread(exc) from exc
                            token = self._keep(answer, exchange.extensions[_retry.SENT_AT])
                            break
                        except Exception as exc:
                            if (token := self._after_failure(exc, single)) is not None:
                                break
                            left = None
                        except BaseException:
                            # A caller's deadline cancelled the early renewal: it counts as a
                            # failed one, so that such deadlines do not renew on every request.
                            if single:
                                self._failures += 1
                            raise
        return token

    async def _atoken(self) -> str:
        """`_token` for the asynchronous client."""
        if (token := self._fresh()) is None:
            failed = self._failed
            async with self._async_lock:
                if (token := self._fresh()) is None and (token := self._after_wait(failed)) is None:
                    left = self._left()
                    while True:
                        single = left is not None
                        exchange = self._exchange(left)
                        try:
                            try:
                                answer = await self.http.send(
                                    exchange, auth=None, follow_redirects=False
                                )
                            except httpx.TransportError as exc:
                                raise _unread(exc) from exc
                            token = self._keep(answer, exchange.extensions[_retry.SENT_AT])
                            break
                        except Exception as exc:
                            if (token := self._after_failure(exc, single)) is not None:
                                break
                            left = None
                        except BaseException:
                            # A caller's deadline cancelled the early renewal: it counts as a
                            # failed one, so that such deadlines do not renew on every request.
                            if single:
                                self._failures += 1
                            raise
        return token

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        if not self._at_service(request):
            yield request
            return
        refusals = _Refusals(request)
        token = self._token()
        request.headers["Authorization"] = f"Bearer {token}"
        while True:
            response = yield request
            if not refusals.resend(response, token, self):
                return
            try:
                response.read()  # frees the connection before waiting for an exchange
            except httpx.TransportError as exc:
                raise _cut_off(exc) from exc
            token = self._token()
            request.headers["Authorization"] = f"Bearer {token}"
            _retry.rewind(request)

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        if not self._at_service(request):
            yield request
            return
        refusals = _Refusals(request)
        token = await self._atoken()
        request.headers["Authorization"] = f"Bearer {token}"
        while True:
            response = yield request
            if not refusals.resend(response, token, self):
                return
            try:
                await response.aread()  # frees the connection before waiting for an exchange
            except httpx.TransportError as exc:
                raise _cut_off(exc) from exc
            token = await self._atoken()
            request.headers["Authorization"] = f"Bearer {token}"
            _retry.rewind(request)


class _Refusals:
    """The refusals of one attempt's token: whether to send the request once more."""

    def __init__(self, request: httpx.Request) -> None:
        # Decided before the request is sent: a transport may buffer content it reads.
        self.replayable = _retry.replayable(request)
        self.resent = False
        self.resent_stale = False

    def resend(self, response: httpx.Response, token: str, auth: _AgentToken) -> bool:
        """After an answer to ``token``: drop it if the service refused it, and say whether to
        send the request again. A refused token that is still the current one is replaced once;
        one that another request already replaced costs no exchange and earns one more resend.
        Any further refusal, or one of content that cannot be sent again, is the answer."""
        if response.status_code != 401:  # each hop is sent on its own: the 401 is to this token
            return False
        current = auth._drop(token)
        if not self.replayable or (self.resent if current else self.resent_stale):
            return False
        if current:
            self.resent = True
        else:
            self.resent_stale = True
        return True


def _origin_of(url: httpx.URL) -> tuple[str, str, int | None]:
    """A URL's scheme, host and port, the port filled in for http and https."""
    return url.scheme, url.host, url.port or {"http": 80, "https": 443}.get(url.scheme)


def _cut_off(exc: httpx.TransportError) -> TransportError:
    """An answer whose body could not be read, such as one cut off."""
    return TransportError(f"the answer could not be read: {exc}", cause=exc)


def _unread(exc: httpx.TransportError) -> TransportError:
    """A token answer whose body could not be read, such as one cut off."""
    return TransportError(f"the token answer could not be read: {exc}", cause=exc)


def _auth(settings: Settings, options: dict[str, Any]) -> _AgentToken | None:
    if not settings.agent_secret:
        return None
    return _AgentToken(
        settings.agent_secret, options["base_url"], dict(options["headers"]), options["timeout"]
    )


def _network(sync: bool, transport: Any) -> dict[str, Any]:
    """The httpx client's transports, each wrapped only to mark the errors it raises. A given
    transport is used for every request. Otherwise requests go direct, or through the proxy
    that ``HTTP_PROXY``, ``HTTPS_PROXY`` or ``ALL_PROXY`` names, except to ``NO_PROXY`` hosts,
    whatever ``trust_env`` the client was given."""
    mark: Any = _Marking if sync else _AsyncMarking
    if transport is not None:
        return {"transport": mark(transport)}
    make: Any = httpx.HTTPTransport if sync else httpx.AsyncHTTPTransport
    # A pattern without a proxy (from NO_PROXY) falls back to the direct transport.
    mounts = {
        pattern: url and make(proxy=url) for pattern, url in get_environment_proxies().items()
    }
    mounts = {pattern: inner and mark(inner) for pattern, inner in mounts.items()}
    return {"transport": mark(make()), "mounts": mounts}


def _qualify(settings: Settings, name: str) -> str:
    if "/" in name:
        return name
    if not settings.organization:
        raise ConfigurationError(
            f"name the index as 'organization/{name}', or set a default organization"
        )
    return f"{settings.organization}/{name}"


def _session(http: httpx.Client | httpx.AsyncClient, response: httpx.Response) -> None:
    """Send the CSRF token a sign-in issued with every later request; httpx keeps the cookie."""
    if token := response.headers.get("x-csrf-token"):
        http.headers["X-Csrf-Token"] = token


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
    search: Search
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
        self.http: httpx.Client = _HTTP(
            retry=retry or RetryPolicy(),
            **options,
            **_network(True, transport),
            auth=auth,
            event_hooks={"response": [self._on_response]},
        )
        if auth is not None:
            auth.http = self.http
        connection = _Connection(base_url=options["base_url"]).set_httpx_client(self.http)
        super().__init__(connection)
        self.indexes = Indexes(connection)
        self.documents = Documents(connection)
        self.search = Search(connection)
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
    search: AsyncSearch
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
        self.http: httpx.AsyncClient = _AsyncHTTP(
            retry=retry or RetryPolicy(),
            **options,
            **_network(False, transport),
            auth=auth,
            event_hooks={"response": [self._on_response]},
        )
        if auth is not None:
            auth.http = self.http
        connection = _Connection(base_url=options["base_url"]).set_async_httpx_client(self.http)
        super().__init__(connection)
        self.indexes = AsyncIndexes(connection)
        self.documents = AsyncDocuments(connection)
        self.search = AsyncSearch(connection)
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
