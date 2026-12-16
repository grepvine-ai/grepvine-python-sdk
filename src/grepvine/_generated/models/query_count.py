from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field


if TYPE_CHECKING:
    from ..models.query_count_group import QueryCountGroup


T = TypeVar("T", bound="QueryCount")


@_attrs_define
class QueryCount:
    """What a count covered. `results` and `documents` count this page; `total_results` and `total_documents` count this
    page and every page before it, so they are the final totals once `has_next` is false. When `has_next` is true the
    count is partial: continue with `page`. Groups count this page only, and a group can appear on several pages.

        Attributes:
            total_results (int): The results counted by this page and every page before it.
            total_documents (int): The documents counted by this page and every page before it.
            results (int): The results a search with `output` `matches` would return: a match, or several matches that share
                lines.
            documents (int): The documents with at least one result.
            groups (list[QueryCountGroup]): With a `delimiter`, the counts of each group in key order; empty without one.
    """

    total_results: int
    total_documents: int
    results: int
    documents: int
    groups: list[QueryCountGroup]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        total_results = self.total_results
        total_documents = self.total_documents
        results = self.results
        documents = self.documents
        groups = []
        for groups_item_data in self.groups:
            groups_item = groups_item_data.to_dict()
            groups.append(groups_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "total_results": total_results,
                "total_documents": total_documents,
                "results": results,
                "documents": documents,
                "groups": groups,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.query_count_group import QueryCountGroup  # noqa: PLC0415

        d = dict(src_dict)
        total_results = d.pop("total_results")

        total_documents = d.pop("total_documents")

        results = d.pop("results")

        documents = d.pop("documents")

        groups = []
        _groups = d.pop("groups")
        for groups_item_data in _groups:
            groups_item = QueryCountGroup.from_dict(groups_item_data)

            groups.append(groups_item)

        query_count = cls(
            total_results=total_results,
            total_documents=total_documents,
            results=results,
            documents=documents,
            groups=groups,
        )

        query_count.additional_properties = d
        return query_count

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
