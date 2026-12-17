from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset


if TYPE_CHECKING:
    from ..models.pagination import Pagination
    from ..models.query_count import QueryCount
    from ..models.query_result import QueryResult


T = TypeVar("T", bound="QueryPage")


@_attrs_define
class QueryPage:
    """A page of search results.

    Attributes:
        results (list[QueryResult]): The results on this page, sorted by key, then line, then offset. With `output`
            `documents`, the first result of each document; with `count`, empty.
        pagination (Pagination): A page may hold fewer results than the requested amount, possibly none, while has_next
            is true; a query page stops at the server's soft time budget and next_page_id resumes exactly after the last
            candidate it examined. Clients continue while has_next is true.
        count (QueryCount): What a count covered. `results` and `documents` count this page; `total_results` and
            `total_documents` count this page and every page before it, so they are the final totals once `has_next` is
            false. When `has_next` is true the count is partial: continue with `page`. Groups count this page only, and a
            group can appear on several pages.
    """

    results: list[QueryResult]
    pagination: Pagination
    count: QueryCount | None = None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        results = []
        for results_item_data in self.results:
            results_item = results_item_data.to_dict()
            results.append(results_item)

        pagination = self.pagination.to_dict()
        _count_value = UNSET if self.count is None else self.count
        count: dict[str, Any] | Unset = UNSET
        if not isinstance(_count_value, Unset):
            count = _count_value.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "results": results,
                "pagination": pagination,
            }
        )
        if count is not UNSET:
            field_dict["count"] = count

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.pagination import Pagination  # noqa: PLC0415
        from ..models.query_count import QueryCount  # noqa: PLC0415
        from ..models.query_result import QueryResult  # noqa: PLC0415

        d = dict(src_dict)
        results = []
        _results = d.pop("results")
        for results_item_data in _results:
            results_item = QueryResult.from_dict(results_item_data)

            results.append(results_item)

        pagination = Pagination.from_dict(d.pop("pagination"))

        _count = d.pop("count", UNSET)
        count: QueryCount | Unset
        if isinstance(_count, Unset):
            count = UNSET
        else:
            count = QueryCount.from_dict(_count)

        query_page = cls(
            results=results,
            pagination=pagination,
            count=(None if isinstance(count, Unset) else count),
        )

        query_page.additional_properties = d
        return query_page

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
