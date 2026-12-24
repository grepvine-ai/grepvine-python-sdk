from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET

from ...models.error import Error
from ...models.query_page import QueryPage
from ...models.query_request import QueryRequest
from ...types import Unset


def _get_kwargs(
    organization: str,
    index: str,
    *,
    body: QueryRequest,
    amount: int | Unset = 50,
    page: str | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    params: dict[str, Any] = {}

    params["amount"] = amount

    params["page"] = page

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/organizations/{organization}/indexes/{index}/query".format(
            organization=quote(str(organization), safe=""),
            index=quote(str(index), safe=""),
        ),
        "params": params,
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Error | QueryPage:
    if response.status_code == 200:
        response_200 = QueryPage.from_dict(response.json())

        return response_200

    response_default = Error.from_dict(response.json())

    return response_default


def _build_response(
    *, client: AuthenticatedClient | Client, response: httpx.Response
) -> Response[Error | QueryPage]:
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
    body: QueryRequest,
    amount: int | Unset = 50,
    page: str | Unset = UNSET,
) -> Response[Error | QueryPage]:
    """Search an index

     Searches every searchable document in the index for a regular expression or literal text, and
    returns each match with the lines it covers, sorted by key, then line, then offset. A metadata
    filter restricts the search to matching documents, and context lines can be returned around each
    result. A pattern or filter that doesn't parse is rejected with 400 and code `invalid_pattern` or
    `invalid_filter`. With `record_filter` the search is over records, the lines that hold one JSON
    object each, and selects them by their fields; one that doesn't parse is rejected with 400 and code
    `invalid_record_filter`, and one with `multiline` with `invalid_query`. `select` says which parts of
    each result to return, with any kind of search and without changing which results there are; one
    that isn't valid is rejected with 400 and code `invalid_select`. Continue with `page` while
    `has_next` is true: a page can be empty while more results follow. Set `output` to `documents` to
    list only the matching documents, or to `count` to count results and documents, grouped by key with
    `delimiter`; narrow any search to keys under `prefix`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        amount (int | Unset):  Default: 50.
        page (str | Unset):
        body (QueryRequest): A search: the pattern, how to match it, which documents to search and
            how much context to return.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Error | QueryPage]
    """

    kwargs = _get_kwargs(
        organization=organization,
        index=index,
        body=body,
        amount=amount,
        page=page,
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
    body: QueryRequest,
    amount: int | Unset = 50,
    page: str | Unset = UNSET,
) -> Error | QueryPage | None:
    """Search an index

     Searches every searchable document in the index for a regular expression or literal text, and
    returns each match with the lines it covers, sorted by key, then line, then offset. A metadata
    filter restricts the search to matching documents, and context lines can be returned around each
    result. A pattern or filter that doesn't parse is rejected with 400 and code `invalid_pattern` or
    `invalid_filter`. With `record_filter` the search is over records, the lines that hold one JSON
    object each, and selects them by their fields; one that doesn't parse is rejected with 400 and code
    `invalid_record_filter`, and one with `multiline` with `invalid_query`. `select` says which parts of
    each result to return, with any kind of search and without changing which results there are; one
    that isn't valid is rejected with 400 and code `invalid_select`. Continue with `page` while
    `has_next` is true: a page can be empty while more results follow. Set `output` to `documents` to
    list only the matching documents, or to `count` to count results and documents, grouped by key with
    `delimiter`; narrow any search to keys under `prefix`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        amount (int | Unset):  Default: 50.
        page (str | Unset):
        body (QueryRequest): A search: the pattern, how to match it, which documents to search and
            how much context to return.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Error | QueryPage
    """

    return sync_detailed(
        organization=organization,
        index=index,
        client=client,
        body=body,
        amount=amount,
        page=page,
    ).parsed


async def asyncio_detailed(
    organization: str,
    index: str,
    *,
    client: AuthenticatedClient,
    body: QueryRequest,
    amount: int | Unset = 50,
    page: str | Unset = UNSET,
) -> Response[Error | QueryPage]:
    """Search an index

     Searches every searchable document in the index for a regular expression or literal text, and
    returns each match with the lines it covers, sorted by key, then line, then offset. A metadata
    filter restricts the search to matching documents, and context lines can be returned around each
    result. A pattern or filter that doesn't parse is rejected with 400 and code `invalid_pattern` or
    `invalid_filter`. With `record_filter` the search is over records, the lines that hold one JSON
    object each, and selects them by their fields; one that doesn't parse is rejected with 400 and code
    `invalid_record_filter`, and one with `multiline` with `invalid_query`. `select` says which parts of
    each result to return, with any kind of search and without changing which results there are; one
    that isn't valid is rejected with 400 and code `invalid_select`. Continue with `page` while
    `has_next` is true: a page can be empty while more results follow. Set `output` to `documents` to
    list only the matching documents, or to `count` to count results and documents, grouped by key with
    `delimiter`; narrow any search to keys under `prefix`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        amount (int | Unset):  Default: 50.
        page (str | Unset):
        body (QueryRequest): A search: the pattern, how to match it, which documents to search and
            how much context to return.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Response[Error | QueryPage]
    """

    kwargs = _get_kwargs(
        organization=organization,
        index=index,
        body=body,
        amount=amount,
        page=page,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    organization: str,
    index: str,
    *,
    client: AuthenticatedClient,
    body: QueryRequest,
    amount: int | Unset = 50,
    page: str | Unset = UNSET,
) -> Error | QueryPage | None:
    """Search an index

     Searches every searchable document in the index for a regular expression or literal text, and
    returns each match with the lines it covers, sorted by key, then line, then offset. A metadata
    filter restricts the search to matching documents, and context lines can be returned around each
    result. A pattern or filter that doesn't parse is rejected with 400 and code `invalid_pattern` or
    `invalid_filter`. With `record_filter` the search is over records, the lines that hold one JSON
    object each, and selects them by their fields; one that doesn't parse is rejected with 400 and code
    `invalid_record_filter`, and one with `multiline` with `invalid_query`. `select` says which parts of
    each result to return, with any kind of search and without changing which results there are; one
    that isn't valid is rejected with 400 and code `invalid_select`. Continue with `page` while
    `has_next` is true: a page can be empty while more results follow. Set `output` to `documents` to
    list only the matching documents, or to `count` to count results and documents, grouped by key with
    `delimiter`; narrow any search to keys under `prefix`.

    Args:
        organization (str): A name: of an account, an organization or an agent. Accounts and
            organizations share one namespace; an agent's name is unique within its organization. A
            name keeps the case it was created with, and any spelling that differs only in case refers
            to it; nothing else in the same namespace can take such a spelling.
        index (str): An index name, unique in its organization. A name keeps the case it was
            created with, and any spelling that differs only in case refers to it; no other index in
            the organization can take such a spelling.
        amount (int | Unset):  Default: 50.
        page (str | Unset):
        body (QueryRequest): A search: the pattern, how to match it, which documents to search and
            how much context to return.

    Raises:
        grepvine.APIError: The service answered with an error.
        grepvine.TransportError: The request could not be delivered.

    Returns:
        Error | QueryPage
    """

    return (
        await asyncio_detailed(
            organization=organization,
            index=index,
            client=client,
            body=body,
            amount=amount,
            page=page,
        )
    ).parsed
