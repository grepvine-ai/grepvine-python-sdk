from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define

from ..types import UNSET, Unset

from ..models.search_from import SearchFrom
from typing import cast
from typing import Literal

if TYPE_CHECKING:
    from ..models.metadata import Metadata


T = TypeVar("T", bound="PutObjectRecord")


@_attrs_define
class PutObjectRecord:
    """One document of a batch to store.

    Attributes:
        key (str): The document's key: a UTF-8, POSIX-style path of at most 1,024 bytes, with no empty, `.` or `..`
            components. Storing a key that exists replaces that document.
        content (str): The document text. A batch carries text only, so every document it stores is searchable.
        metadata (Metadata): Document metadata as a request sends it. Values are plain or tagged.
        if_match (str): A revision. The document is stored only if it still has this revision; otherwise its result has
            the error `precondition_failed`.
        if_none_match (Literal['*']): Set to `*` to store the document only if no document has this key yet; otherwise
            its result has the error `precondition_failed`.
        search_from (SearchFrom): Where a search starts matching the document. `start` (the default) searches every
            line.
            `frontmatter` starts after a leading frontmatter block: a first line of `---` and a closing line of
            `---` or `...`, ending within the first 64 KiB and followed by at least one more line. A document
            without such a block is searched whole. The document is stored and returned unchanged, and results
            report its own line numbers; the lines before the start never match. Optional.
    """

    key: str
    content: str
    metadata: Metadata | None = None
    if_match: str | None = None
    if_none_match: Literal["*"] | None = None
    search_from: SearchFrom | None = None

    def to_dict(self) -> dict[str, Any]:
        key = self.key
        content = self.content
        _metadata_value = UNSET if self.metadata is None else self.metadata
        metadata: dict[str, Any] | Unset = UNSET
        if not isinstance(_metadata_value, Unset):
            metadata = _metadata_value.to_dict()
        _if_match_value = UNSET if self.if_match is None else self.if_match
        if_match = _if_match_value
        _if_none_match_value = UNSET if self.if_none_match is None else self.if_none_match
        if_none_match = _if_none_match_value
        _search_from_value = UNSET if self.search_from is None else self.search_from
        search_from: str | Unset = UNSET
        if not isinstance(_search_from_value, Unset):
            search_from = _search_from_value.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "key": key,
                "content": content,
            }
        )
        if metadata is not UNSET:
            field_dict["metadata"] = metadata
        if if_match is not UNSET:
            field_dict["if_match"] = if_match
        if if_none_match is not UNSET:
            field_dict["if_none_match"] = if_none_match
        if search_from is not UNSET:
            field_dict["search_from"] = search_from

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.metadata import Metadata  # noqa: PLC0415

        d = dict(src_dict)
        key = d.pop("key")

        content = d.pop("content")

        _metadata = d.pop("metadata", UNSET)
        metadata: Metadata | Unset
        if isinstance(_metadata, Unset):
            metadata = UNSET
        else:
            metadata = Metadata.from_dict(_metadata)

        if_match = d.pop("if_match", UNSET)

        if_none_match = cast(Literal["*"] | Unset, d.pop("if_none_match", UNSET))
        if if_none_match != "*" and not isinstance(if_none_match, Unset):
            raise ValueError(f"if_none_match must match const '*', got '{if_none_match}'")

        _search_from = d.pop("search_from", UNSET)
        search_from: SearchFrom | Unset
        if isinstance(_search_from, Unset):
            search_from = UNSET
        else:
            search_from = SearchFrom(_search_from)

        put_object_record = cls(
            key=key,
            content=content,
            metadata=(None if isinstance(metadata, Unset) else metadata),
            if_match=(None if isinstance(if_match, Unset) else if_match),
            if_none_match=(None if isinstance(if_none_match, Unset) else if_none_match),
            search_from=(None if isinstance(search_from, Unset) else search_from),
        )

        return put_object_record
