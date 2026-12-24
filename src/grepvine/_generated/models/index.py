from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.index_state import IndexState
from ..models.permission import Permission
from ..models.records import Records
from uuid import UUID
import datetime

if TYPE_CHECKING:
    from ..models.index_tags import IndexTags


T = TypeVar("T", bound="Index")


@_attrs_define
class Index:
    """An index as a read of that one index returns it, which adds the progress of its background optimization.

    Attributes:
        id (UUID): The index's unique ID.
        organization (str): A name: of an account, an organization or an agent. Accounts and organizations share one
            namespace; an agent's name is unique within its organization. A name keeps the case it was created with, and any
            spelling that differs only in case refers to it; nothing else in the same namespace can take such a spelling.
        name (str): An index name, unique in its organization. A name keeps the case it was created with, and any
            spelling that differs only in case refers to it; no other index in the organization can take such a spelling.
        canonical_id (str): A stable identifier for the index, currently the same as `id`.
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
        state (IndexState): Where an index is in its life. `creating`: not usable yet. `ready`: the only state that
            answers searches. `recreate_required`: answers nothing until it is deleted and created again, or recreated by
            support, and its documents written again. `deleting`: deletion is in progress. `delete_failed`: deletion did not
            finish and is retried.
        document_count (int): The number of documents in the index.
        content_bytes (int): The total size of the documents' content, in bytes.
        created_at (datetime.datetime): When the index was created.
        permissions (list[Permission]): What the caller may do with this index, among `search`, `read`, `write` and
            `manage_index`.
        last_updated_at (datetime.datetime): When a document was last stored or deleted. Omitted when that is not known,
            such as before the first write.
        optimization_progress_percent (int): How far the background optimization of this index has progressed, as a
            percentage. Omitted when no optimization is running.
    """

    id: UUID
    organization: str
    name: str
    canonical_id: str
    description: str
    tags: IndexTags
    records: Records
    state: IndexState
    document_count: int
    content_bytes: int
    created_at: datetime.datetime
    permissions: list[Permission]
    last_updated_at: datetime.datetime | None = None
    optimization_progress_percent: int | None = None
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = str(self.id)
        organization = self.organization
        name = self.name
        canonical_id = self.canonical_id
        description = self.description
        tags = self.tags.to_dict()
        records = self.records.value
        state = self.state.value
        document_count = self.document_count
        content_bytes = self.content_bytes
        created_at = self.created_at.isoformat()
        permissions = []
        for permissions_item_data in self.permissions:
            permissions_item = permissions_item_data.value
            permissions.append(permissions_item)

        _last_updated_at_value = UNSET if self.last_updated_at is None else self.last_updated_at
        last_updated_at: str | Unset = UNSET
        if not isinstance(_last_updated_at_value, Unset):
            last_updated_at = _last_updated_at_value.isoformat()
        _optimization_progress_percent_value = (
            UNSET
            if self.optimization_progress_percent is None
            else self.optimization_progress_percent
        )
        optimization_progress_percent = _optimization_progress_percent_value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "organization": organization,
                "name": name,
                "canonical_id": canonical_id,
                "description": description,
                "tags": tags,
                "records": records,
                "state": state,
                "document_count": document_count,
                "content_bytes": content_bytes,
                "created_at": created_at,
                "permissions": permissions,
            }
        )
        if last_updated_at is not UNSET:
            field_dict["last_updated_at"] = last_updated_at
        if optimization_progress_percent is not UNSET:
            field_dict["optimization_progress_percent"] = optimization_progress_percent

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.index_tags import IndexTags  # noqa: PLC0415

        d = dict(src_dict)
        id = UUID(d.pop("id"))

        organization = d.pop("organization")

        name = d.pop("name")

        canonical_id = d.pop("canonical_id")

        description = d.pop("description")

        tags = IndexTags.from_dict(d.pop("tags"))

        records = Records(d.pop("records"))

        state = IndexState(d.pop("state"))

        document_count = d.pop("document_count")

        content_bytes = d.pop("content_bytes")

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        permissions = []
        _permissions = d.pop("permissions")
        for permissions_item_data in _permissions:
            permissions_item = Permission(permissions_item_data)

            permissions.append(permissions_item)

        _last_updated_at = d.pop("last_updated_at", UNSET)
        last_updated_at: datetime.datetime | Unset
        if isinstance(_last_updated_at, Unset):
            last_updated_at = UNSET
        else:
            last_updated_at = datetime.datetime.fromisoformat(_last_updated_at)

        optimization_progress_percent = d.pop("optimization_progress_percent", UNSET)

        index = cls(
            id=id,
            organization=organization,
            name=name,
            canonical_id=canonical_id,
            description=description,
            tags=tags,
            records=records,
            state=state,
            document_count=document_count,
            content_bytes=content_bytes,
            created_at=created_at,
            permissions=permissions,
            last_updated_at=(None if isinstance(last_updated_at, Unset) else last_updated_at),
            optimization_progress_percent=(
                None
                if isinstance(optimization_progress_percent, Unset)
                else optimization_progress_percent
            ),
        )

        index.additional_properties = d
        return index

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
