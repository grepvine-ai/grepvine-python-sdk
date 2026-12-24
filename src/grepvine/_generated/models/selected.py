from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset


if TYPE_CHECKING:
    from ..models.selected_record import SelectedRecord


T = TypeVar("T", bound="Selected")


@_attrs_define
class Selected:
    """The parts of a result that the query's `select` named, by where they come from. Present only when the query has a
    `select`.

        Attributes:
            record (SelectedRecord): The fields named in `select.record`, by path. Present only when the query names any. A
                value is the line's own, whole when it is an object or an array, and null when it is null; a field the line does
                not have is left out. A path that leads through an array, such as `items.sku` where `items` is an array of
                objects, gives an array of the values found.
            record_truncated (bool): Whether fields the line has were left out of `record`, because their values did not fit
                in 64 KiB in all. They are taken in the order of `select.record`. Present only with `record`.
    """

    record: SelectedRecord | None = None
    record_truncated: bool | None = None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        _record_value = UNSET if self.record is None else self.record
        record: dict[str, Any] | Unset = UNSET
        if not isinstance(_record_value, Unset):
            record = _record_value.to_dict()
        _record_truncated_value = UNSET if self.record_truncated is None else self.record_truncated
        record_truncated = _record_truncated_value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if record is not UNSET:
            field_dict["record"] = record
        if record_truncated is not UNSET:
            field_dict["record_truncated"] = record_truncated

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.selected_record import SelectedRecord  # noqa: PLC0415

        d = dict(src_dict)
        _record = d.pop("record", UNSET)
        record: SelectedRecord | Unset
        if isinstance(_record, Unset):
            record = UNSET
        else:
            record = SelectedRecord.from_dict(_record)

        record_truncated = d.pop("record_truncated", UNSET)

        selected = cls(
            record=(None if isinstance(record, Unset) else record),
            record_truncated=(None if isinstance(record_truncated, Unset) else record_truncated),
        )

        selected.additional_properties = d
        return selected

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
