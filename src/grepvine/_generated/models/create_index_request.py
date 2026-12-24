from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define

from ..types import UNSET, Unset

from ..models.records import Records

if TYPE_CHECKING:
    from ..models.index_tags import IndexTags


T = TypeVar("T", bound="CreateIndexRequest")


@_attrs_define
class CreateIndexRequest:
    """A new index.

    Attributes:
        name (str): An index name, unique in its organization. A name keeps the case it was created with, and any
            spelling that differs only in case refers to it; no other index in the organization can take such a spelling.
        description (str): What the index holds, in Markdown. Empty when no description was set. Clients render it
            without raw HTML.
        tags (IndexTags): Key/value labels on the index, for example the commit it was synced from. At most 64 tags. A
            key is 1 to 128 characters without whitespace or control characters; a value is at most 1,024 characters without
            control characters. Empty when none was set.
        records (Records): Whether a document's lines are read as records, which a search can select by their fields
            with
            `record_filter`. A record is a line that is one JSON object, with no number beyond the range of a 64-bit float.
            `auto` reads the records of
            a document named `.jsonl` or `.ndjson`, or of one where at least half of the first 200 non-blank
            lines that end within 64 KiB of where its search starts are records, and no line of any other document, so prose
            or code that quotes a JSON line is
            not read. `on` reads every line that is a record, whatever the rest of the document holds. `off`
            reads none: a search with `record_filter` never returns a line of the document, and
            storing it does not pay for reading its fields. Either way the document is stored unchanged and a
            text search reads every line. It is applied when the document is stored; changing an index's
            `records` does not change the documents already in it.
    """

    name: str
    description: str | None = None
    tags: IndexTags | None = None
    records: Records | None = None

    def to_dict(self) -> dict[str, Any]:
        name = self.name
        _description_value = UNSET if self.description is None else self.description
        description = _description_value
        _tags_value = UNSET if self.tags is None else self.tags
        tags: dict[str, Any] | Unset = UNSET
        if not isinstance(_tags_value, Unset):
            tags = _tags_value.to_dict()
        _records_value = UNSET if self.records is None else self.records
        records: str | Unset = UNSET
        if not isinstance(_records_value, Unset):
            records = _records_value.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "name": name,
            }
        )
        if description is not UNSET:
            field_dict["description"] = description
        if tags is not UNSET:
            field_dict["tags"] = tags
        if records is not UNSET:
            field_dict["records"] = records

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.index_tags import IndexTags  # noqa: PLC0415

        d = dict(src_dict)
        name = d.pop("name")

        description = d.pop("description", UNSET)

        _tags = d.pop("tags", UNSET)
        tags: IndexTags | Unset
        if isinstance(_tags, Unset):
            tags = UNSET
        else:
            tags = IndexTags.from_dict(_tags)

        _records = d.pop("records", UNSET)
        records: Records | Unset
        if isinstance(_records, Unset):
            records = UNSET
        else:
            records = Records(_records)

        create_index_request = cls(
            name=name,
            description=(None if isinstance(description, Unset) else description),
            tags=(None if isinstance(tags, Unset) else tags),
            records=(None if isinstance(records, Unset) else records),
        )

        return create_index_request
