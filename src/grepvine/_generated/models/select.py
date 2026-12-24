from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast


T = TypeVar("T", bound="Select")


@_attrs_define
class Select:
    """Which parts of each result to return. Without it a result has its text. With it a result has only the parts named
    here, besides its key, revision, position, matches and context lines, which are always returned. It never changes
    which results a search finds, so `count` is the same with it.

        Attributes:
            text (bool): Whether to return the text of the lines the result covers, in `text`. When false `text` is empty.
                Default: False.
            record (list[str]): The fields to return, in `selected.record`, of a result that is one line holding one JSON
                object, such as `["ts", "http.status"]`. A field is named by its path, as in `record_filter` but always without
                quotes: `user.email`, `@timestamp`. It works whatever the `records` setting of the document. A result that is
                not such a line, or has none of the fields, is still returned; use `record_filter` to find only records.
    """

    text: bool = False
    record: list[str] = _attrs_field(factory=list)

    def to_dict(self) -> dict[str, Any]:
        _text_value = UNSET if self.text is None else self.text
        text = _text_value
        _record_value = UNSET if not self.record else self.record
        record: list[str] | Unset = UNSET
        if not isinstance(_record_value, Unset):
            record = _record_value

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if text is not UNSET:
            field_dict["text"] = text
        if record is not UNSET:
            field_dict["record"] = record

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        text = d.pop("text", UNSET)

        record = cast(list[str], d.pop("record", UNSET))

        select = cls(
            text=(False if isinstance(text, Unset) else text),
            record=([] if isinstance(record, Unset) else record),
        )

        return select
