from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response

from ...models.error import Error
from ...models.username_availability import UsernameAvailability


def _get_kwargs(
    name: str,
) -> dict[str, Any]:

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/auth/usernames/{name}".format(
            name=quote(str(name), safe=""),
        ),
    }

    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Error | UsernameAvailability:
    if response.status_code == 200:
        response_200 = UsernameAvailability.from_dict(response.json())

        return response_200

    response_default = Error.from_dict(response.json())

    return response_default


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[Error | UsernameAvailability]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    name: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Error | UsernameAvailability]:
    """Check whether a username is available

     Reports whether an account can register this username now. Accounts and organizations share one
    namespace, so a name either one holds, in any case, is taken. The answer can change before the name
    is registered. After too many checks from one address, this answers 429 with Retry-After: wait that
    long and retry, or let registration decide.

    Args:
        name (str): A name: of an account, an organization or an agent. Accounts and organizations
            share one namespace; an agent's name is unique within its organization. A name keeps the
            case it was created with, and any spelling that differs only in case refers to it; nothing
            else in the same namespace can take such a spelling.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Error | UsernameAvailability]
    """

    kwargs = _get_kwargs(
        name=name,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    name: str,
    *,
    client: AuthenticatedClient | Client,
) -> Error | UsernameAvailability | None:
    """Check whether a username is available

     Reports whether an account can register this username now. Accounts and organizations share one
    namespace, so a name either one holds, in any case, is taken. The answer can change before the name
    is registered. After too many checks from one address, this answers 429 with Retry-After: wait that
    long and retry, or let registration decide.

    Args:
        name (str): A name: of an account, an organization or an agent. Accounts and organizations
            share one namespace; an agent's name is unique within its organization. A name keeps the
            case it was created with, and any spelling that differs only in case refers to it; nothing
            else in the same namespace can take such a spelling.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Error | UsernameAvailability
    """

    return sync_detailed(
        name=name,
        client=client,
    ).parsed


async def asyncio_detailed(
    name: str,
    *,
    client: AuthenticatedClient | Client,
) -> Response[Error | UsernameAvailability]:
    """Check whether a username is available

     Reports whether an account can register this username now. Accounts and organizations share one
    namespace, so a name either one holds, in any case, is taken. The answer can change before the name
    is registered. After too many checks from one address, this answers 429 with Retry-After: wait that
    long and retry, or let registration decide.

    Args:
        name (str): A name: of an account, an organization or an agent. Accounts and organizations
            share one namespace; an agent's name is unique within its organization. A name keeps the
            case it was created with, and any spelling that differs only in case refers to it; nothing
            else in the same namespace can take such a spelling.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Error | UsernameAvailability]
    """

    kwargs = _get_kwargs(
        name=name,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    name: str,
    *,
    client: AuthenticatedClient | Client,
) -> Error | UsernameAvailability | None:
    """Check whether a username is available

     Reports whether an account can register this username now. Accounts and organizations share one
    namespace, so a name either one holds, in any case, is taken. The answer can change before the name
    is registered. After too many checks from one address, this answers 429 with Retry-After: wait that
    long and retry, or let registration decide.

    Args:
        name (str): A name: of an account, an organization or an agent. Accounts and organizations
            share one namespace; an agent's name is unique within its organization. A name keeps the
            case it was created with, and any spelling that differs only in case refers to it; nothing
            else in the same namespace can take such a spelling.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Error | UsernameAvailability
    """

    return (
        await asyncio_detailed(
            name=name,
            client=client,
        )
    ).parsed
