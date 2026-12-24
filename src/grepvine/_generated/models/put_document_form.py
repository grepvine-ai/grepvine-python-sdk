from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define
import json
from .. import types

from ..types import UNSET, Unset

from ..models.records import Records
from ..models.search_from import SearchFrom
from ..types import File
from io import BytesIO

if TYPE_CHECKING:
    from ..models.metadata import Metadata


T = TypeVar("T", bound="PutDocumentForm")


@_attrs_define
class PutDocumentForm:
    """One document to store, sent as multipart form fields.

    Attributes:
        key (str): The document's key: a UTF-8, POSIX-style path of at most 1,024 bytes, with no empty, `.` or `..`
            components. Storing a key that exists replaces that document.
        content (File): The document bytes, at most 1 GiB. Valid UTF-8 of at most 100 MiB is searchable; other content
            is stored without being searchable.
        metadata (Metadata): Document metadata as a request sends it. Values are plain or tagged.
        search_from (SearchFrom): Where a search starts matching the document. `start` (the default) searches every
            line.
            `frontmatter` starts after a leading frontmatter block: a first line of `---` and a closing line of
            `---` or `...`, ending within the first 64 KiB and followed by at least one more line. A document
            without such a block is searched whole. The document is stored and returned unchanged, and results
            report its own line numbers; the lines before the start never match. Optional.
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

    key: str
    content: File
    metadata: Metadata | None = None
    search_from: SearchFrom | None = None
    records: Records | None = None

    def to_dict(self) -> dict[str, Any]:
        key = self.key
        content = self.content.to_tuple()

        _metadata_value = UNSET if self.metadata is None else self.metadata
        metadata: dict[str, Any] | Unset = UNSET
        if not isinstance(_metadata_value, Unset):
            metadata = _metadata_value.to_dict()
        _search_from_value = UNSET if self.search_from is None else self.search_from
        search_from: str | Unset = UNSET
        if not isinstance(_search_from_value, Unset):
            search_from = _search_from_value.value

        _records_value = UNSET if self.records is None else self.records
        records: str | Unset = UNSET
        if not isinstance(_records_value, Unset):
            records = _records_value.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "key": key,
                "content": content,
            }
        )
        if metadata is not UNSET:
            field_dict["metadata"] = metadata
        if search_from is not UNSET:
            field_dict["search_from"] = search_from
        if records is not UNSET:
            field_dict["records"] = records

        return field_dict

    def to_multipart(self) -> types.RequestFiles:
        files: types.RequestFiles = []

        files.append(("key", (None, str(self.key).encode(), "text/plain")))

        files.append(("content", self.content.to_tuple()))

        if self.metadata is not None and not isinstance(self.metadata, Unset):
            files.append(
                (
                    "metadata",
                    (None, json.dumps(self.metadata.to_dict()).encode(), "application/json"),
                )
            )

        if self.search_from is not None and not isinstance(self.search_from, Unset):
            files.append(
                ("search_from", (None, str(self.search_from.value).encode(), "text/plain"))
            )

        if self.records is not None and not isinstance(self.records, Unset):
            files.append(("records", (None, str(self.records.value).encode(), "text/plain")))

        return files

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.metadata import Metadata  # noqa: PLC0415

        d = dict(src_dict)
        key = d.pop("key")

        content = File(payload=BytesIO(d.pop("content")))

        _metadata = d.pop("metadata", UNSET)
        metadata: Metadata | Unset
        if isinstance(_metadata, Unset):
            metadata = UNSET
        else:
            metadata = Metadata.from_dict(_metadata)

        _search_from = d.pop("search_from", UNSET)
        search_from: SearchFrom | Unset
        if isinstance(_search_from, Unset):
            search_from = UNSET
        else:
            search_from = SearchFrom(_search_from)

        _records = d.pop("records", UNSET)
        records: Records | Unset
        if isinstance(_records, Unset):
            records = UNSET
        else:
            records = Records(_records)

        put_document_form = cls(
            key=key,
            content=content,
            metadata=(None if isinstance(metadata, Unset) else metadata),
            search_from=(None if isinstance(search_from, Unset) else search_from),
            records=(None if isinstance(records, Unset) else records),
        )

        return put_document_form
