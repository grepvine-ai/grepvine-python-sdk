from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field


T = TypeVar("T", bound="QueryCountGroup")


@_attrs_define
class QueryCountGroup:
    """The counts of the documents in one group.

    Attributes:
        prefix (str): The key through the first delimiter after the request's `prefix`, standing for every document
            under it, or the whole key of a document with no delimiter there.
        results (int):
        documents (int):
    """

    prefix: str
    results: int
    documents: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        prefix = self.prefix
        results = self.results
        documents = self.documents

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "prefix": prefix,
                "results": results,
                "documents": documents,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        prefix = d.pop("prefix")

        results = d.pop("results")

        documents = d.pop("documents")

        query_count_group = cls(
            prefix=prefix,
            results=results,
            documents=documents,
        )

        query_count_group.additional_properties = d
        return query_count_group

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
