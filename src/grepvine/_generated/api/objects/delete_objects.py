from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET

from ...models.delete_objects_request import DeleteObjectsRequest
from ...models.error import Error
from ...models.mutation_batch_result import MutationBatchResult
from ...types import Unset


def _get_kwargs(
    organization: str,
    index: str,
    *,
    body: DeleteObjectsRequest,
    idempotency_key: str | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}
    if not isinstance(idempotency_key, Unset):
        headers["Idempotency-Key"] = idempotency_key

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/organizations/{organization}/indexes/{index}/objects:delete".format(
            organization=quote(str(organization), safe=""),
            index=quote(str(index), safe=""),
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Error | MutationBatchResult:
    if response.status_code == 200:
        response_200 = MutationBatchResult.from_dict(response.json())

        return response_200

    response_default = Error.from_dict(response.json())

    return response_default


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[Error | MutationBatchResult]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    organization: str,
    index: str,
    *,
    client: AuthenticatedClient,
    body: DeleteObjectsRequest,
    idempotency_key: str | Unset = UNSET,
) -> Response[Error | MutationBatchResult]:
    """Delete a batch of documents

     Deletes up to 2,048 documents. Each document is deleted on its own: a document that does not
    exist or whose precondition fails is not deleted, the others are, and the result of each document
    says which happened. Retrying with the same Idempotency-Key returns the same results. The body is
    at most 128 MiB; a larger one is refused with 413 `request_too_large`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        idempotency_key (str | Unset):
        body (DeleteObjectsRequest): The documents to delete.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Error | MutationBatchResult]
    """

    kwargs = _get_kwargs(
        organization=organization,
        index=index,
        body=body,
        idempotency_key=idempotency_key,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    organization: str,
    index: str,
    *,
    client: AuthenticatedClient,
    body: DeleteObjectsRequest,
    idempotency_key: str | Unset = UNSET,
) -> Error | MutationBatchResult | None:
    """Delete a batch of documents

     Deletes up to 2,048 documents. Each document is deleted on its own: a document that does not
    exist or whose precondition fails is not deleted, the others are, and the result of each document
    says which happened. Retrying with the same Idempotency-Key returns the same results. The body is
    at most 128 MiB; a larger one is refused with 413 `request_too_large`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        idempotency_key (str | Unset):
        body (DeleteObjectsRequest): The documents to delete.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Error | MutationBatchResult
    """

    return sync_detailed(
        organization=organization,
        index=index,
        client=client,
        body=body,
        idempotency_key=idempotency_key,
    ).parsed


async def asyncio_detailed(
    organization: str,
    index: str,
    *,
    client: AuthenticatedClient,
    body: DeleteObjectsRequest,
    idempotency_key: str | Unset = UNSET,
) -> Response[Error | MutationBatchResult]:
    """Delete a batch of documents

     Deletes up to 2,048 documents. Each document is deleted on its own: a document that does not
    exist or whose precondition fails is not deleted, the others are, and the result of each document
    says which happened. Retrying with the same Idempotency-Key returns the same results. The body is
    at most 128 MiB; a larger one is refused with 413 `request_too_large`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        idempotency_key (str | Unset):
        body (DeleteObjectsRequest): The documents to delete.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Error | MutationBatchResult]
    """

    kwargs = _get_kwargs(
        organization=organization,
        index=index,
        body=body,
        idempotency_key=idempotency_key,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    organization: str,
    index: str,
    *,
    client: AuthenticatedClient,
    body: DeleteObjectsRequest,
    idempotency_key: str | Unset = UNSET,
) -> Error | MutationBatchResult | None:
    """Delete a batch of documents

     Deletes up to 2,048 documents. Each document is deleted on its own: a document that does not
    exist or whose precondition fails is not deleted, the others are, and the result of each document
    says which happened. Retrying with the same Idempotency-Key returns the same results. The body is
    at most 128 MiB; a larger one is refused with 413 `request_too_large`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        idempotency_key (str | Unset):
        body (DeleteObjectsRequest): The documents to delete.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Error | MutationBatchResult
    """

    return (
        await asyncio_detailed(
            organization=organization,
            index=index,
            client=client,
            body=body,
            idempotency_key=idempotency_key,
        )
    ).parsed
