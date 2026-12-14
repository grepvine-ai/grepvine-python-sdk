from http import HTTPStatus
from typing import Any, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response

from ...models.change_password_request import ChangePasswordRequest
from ...models.error import Error


def _get_kwargs(
    *,
    body: ChangePasswordRequest,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": "put",
        "url": "/auth/password",
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Any | Error:
    if response.status_code == 204:
        response_204 = cast(Any, None)
        return response_204

    if response.status_code == 401:
        response_401 = Error.from_dict(response.json())

        return response_401

    if response.status_code == 403:
        response_403 = Error.from_dict(response.json())

        return response_403

    response_default = Error.from_dict(response.json())

    return response_default


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[Any | Error]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient | Client,
    body: ChangePasswordRequest,
) -> Response[Any | Error]:
    """Change the current password

     Changes the signed-in account's password after checking the current one. Every other session of the
    account is signed out; the session that made the request stays signed in, and API keys keep working.
    A 403 with code `incorrect_password` means the current password was wrong.

    Args:
        body (ChangePasswordRequest): The current password and its replacement.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Any | Error]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: AuthenticatedClient | Client,
    body: ChangePasswordRequest,
) -> Any | Error | None:
    """Change the current password

     Changes the signed-in account's password after checking the current one. Every other session of the
    account is signed out; the session that made the request stays signed in, and API keys keep working.
    A 403 with code `incorrect_password` means the current password was wrong.

    Args:
        body (ChangePasswordRequest): The current password and its replacement.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Any | Error
    """

    return sync_detailed(
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    *,
    client: AuthenticatedClient | Client,
    body: ChangePasswordRequest,
) -> Response[Any | Error]:
    """Change the current password

     Changes the signed-in account's password after checking the current one. Every other session of the
    account is signed out; the session that made the request stays signed in, and API keys keep working.
    A 403 with code `incorrect_password` means the current password was wrong.

    Args:
        body (ChangePasswordRequest): The current password and its replacement.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Any | Error]
    """

    kwargs = _get_kwargs(
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: AuthenticatedClient | Client,
    body: ChangePasswordRequest,
) -> Any | Error | None:
    """Change the current password

     Changes the signed-in account's password after checking the current one. Every other session of the
    account is signed out; the session that made the request stays signed in, and API keys keep working.
    A 403 with code `incorrect_password` means the current password was wrong.

    Args:
        body (ChangePasswordRequest): The current password and its replacement.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Any | Error
    """

    return (
        await asyncio_detailed(
            client=client,
            body=body,
        )
    ).parsed
