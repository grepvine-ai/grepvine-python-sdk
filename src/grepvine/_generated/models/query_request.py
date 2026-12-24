from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, TYPE_CHECKING

from attrs import define as _attrs_define

from ..types import UNSET, Unset

from ..models.query_request_mode import QueryRequestMode
from ..models.query_request_output import QueryRequestOutput

if TYPE_CHECKING:
    from ..models.select import Select


T = TypeVar("T", bound="QueryRequest")


@_attrs_define
class QueryRequest:
    """A search: the pattern, how to match it, which documents to search and how much context to return.

    Attributes:
        pattern (str): What to search for: an RE2 regular expression, or literal text when `mode` is `literal`.
            Required; at most 8,192 characters of valid UTF-8.
        mode (QueryRequestMode): How to read the pattern: `regex` (the default) for RE2 syntax, without backreferences
            or lookaround, or `literal` to match its bytes exactly, with no escaping needed. Default:
            QueryRequestMode.REGEX.
        case_sensitive (bool): Whether case must match. Defaults to true. False matches under Unicode simple case
            folding; in a regex, `(?i)` does the same for part of the pattern. Default: True.
        whole_word (bool): Match only where the characters on either side of the match aren't word characters: letters,
            digits or `_`. Defaults to false. Valid only in literal mode. Default: False.
        multiline (bool): Let a match span lines. Without it a pattern matches within one line, `^` and `$` mark the
            line's edges, and a character class never matches a line break; a pattern that contains a line break is
            rejected. With it the pattern is matched against the whole document, `^` and `$` still mark line edges, `\\A`
            and `\\z` mark the document's edges, and a match may contain line breaks. Default: False.
        filter_ (str): Search only the documents whose metadata matches this expression, such as `path STARTSWITH 'src/'
            AND size < 1048576`. At most 8,192 characters. Omit it to search every document.
        record_filter (str): Match only lines that are records and whose fields match this expression, such as `level =
            'error' AND status >= 500`. A record is a line that holds one JSON object, as each line of a JSONL document
            does; its fields are the object's values by path, such as `user.email`, and a field of an array matches when any
            element does. The expression uses the syntax of `filter`, with a field name in double quotes when it is not a
            plain name, as in `"@timestamp"`. `filter` chooses the documents to search and `record_filter` the lines within
            them. A document stored with `records` `off`, the default of an index, has no records. An empty expression is
            the same as none. At most 8,192 bytes. It cannot be combined with `multiline`.
        select (Select): Which parts of each result to return. Without it a result has its text. With it a result has
            only the parts named here, besides its key, revision, position, matches and context lines, which are always
            returned. It never changes which results a search finds, so `count` is the same with it.
        lines_before (int): How many lines before each result to return with it, from the same document. Default: 0.
        lines_after (int): How many lines after each result to return with it, from the same document. Default: 0.
        output (QueryRequestOutput): What a page returns. `matches` (the default) returns every result. `documents`
            returns one result per matching document, its first, and is the cheapest way to find which documents match;
            `amount` then counts documents. `count` returns no results, only `count`: how many results and documents the
            page covered, grouped by `delimiter` when it is set. A count can take several pages on a large index:
            `total_results` and `total_documents` count every page so far, and are final once `has_next` is false. Default:
            QueryRequestOutput.MATCHES.
        prefix (str): Search only the documents whose keys start with this prefix, compared byte for byte. At most 1,024
            bytes.
        delimiter (str): With `output` `count`, count each matching document in the group named by its key through the
            first delimiter after `prefix`, or by its whole key when no delimiter follows, as `common_prefixes` fold keys in
            a document listing. A page then holds at most `amount` groups. Valid only with `count`.
    """

    pattern: str
    mode: QueryRequestMode = QueryRequestMode.REGEX
    case_sensitive: bool = True
    whole_word: bool = False
    multiline: bool = False
    filter_: str | None = None
    record_filter: str | None = None
    select: Select | None = None
    lines_before: int = 0
    lines_after: int = 0
    output: QueryRequestOutput = QueryRequestOutput.MATCHES
    prefix: str | None = None
    delimiter: str | None = None

    def to_dict(self) -> dict[str, Any]:
        pattern = self.pattern
        _mode_value = UNSET if self.mode is None else self.mode
        mode: str | Unset = UNSET
        if not isinstance(_mode_value, Unset):
            mode = _mode_value.value

        _case_sensitive_value = UNSET if self.case_sensitive is None else self.case_sensitive
        case_sensitive = _case_sensitive_value
        _whole_word_value = UNSET if self.whole_word is None else self.whole_word
        whole_word = _whole_word_value
        _multiline_value = UNSET if self.multiline is None else self.multiline
        multiline = _multiline_value
        _filter__value = UNSET if self.filter_ is None else self.filter_
        filter_ = _filter__value
        _record_filter_value = UNSET if self.record_filter is None else self.record_filter
        record_filter = _record_filter_value
        _select_value = UNSET if self.select is None else self.select
        select: dict[str, Any] | Unset = UNSET
        if not isinstance(_select_value, Unset):
            select = _select_value.to_dict()
        _lines_before_value = UNSET if self.lines_before is None else self.lines_before
        lines_before = _lines_before_value
        _lines_after_value = UNSET if self.lines_after is None else self.lines_after
        lines_after = _lines_after_value
        _output_value = UNSET if self.output is None else self.output
        output: str | Unset = UNSET
        if not isinstance(_output_value, Unset):
            output = _output_value.value

        _prefix_value = UNSET if self.prefix is None else self.prefix
        prefix = _prefix_value
        _delimiter_value = UNSET if self.delimiter is None else self.delimiter
        delimiter = _delimiter_value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "pattern": pattern,
            }
        )
        if mode is not UNSET:
            field_dict["mode"] = mode
        if case_sensitive is not UNSET:
            field_dict["case_sensitive"] = case_sensitive
        if whole_word is not UNSET:
            field_dict["whole_word"] = whole_word
        if multiline is not UNSET:
            field_dict["multiline"] = multiline
        if filter_ is not UNSET:
            field_dict["filter"] = filter_
        if record_filter is not UNSET:
            field_dict["record_filter"] = record_filter
        if select is not UNSET:
            field_dict["select"] = select
        if lines_before is not UNSET:
            field_dict["lines_before"] = lines_before
        if lines_after is not UNSET:
            field_dict["lines_after"] = lines_after
        if output is not UNSET:
            field_dict["output"] = output
        if prefix is not UNSET:
            field_dict["prefix"] = prefix
        if delimiter is not UNSET:
            field_dict["delimiter"] = delimiter

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.select import Select  # noqa: PLC0415

        d = dict(src_dict)
        pattern = d.pop("pattern")

        _mode = d.pop("mode", UNSET)
        mode: QueryRequestMode | Unset
        if isinstance(_mode, Unset):
            mode = UNSET
        else:
            mode = QueryRequestMode(_mode)

        case_sensitive = d.pop("case_sensitive", UNSET)

        whole_word = d.pop("whole_word", UNSET)

        multiline = d.pop("multiline", UNSET)

        filter_ = d.pop("filter", UNSET)

        record_filter = d.pop("record_filter", UNSET)

        _select = d.pop("select", UNSET)
        select: Select | Unset
        if isinstance(_select, Unset):
            select = UNSET
        else:
            select = Select.from_dict(_select)

        lines_before = d.pop("lines_before", UNSET)

        lines_after = d.pop("lines_after", UNSET)

        _output = d.pop("output", UNSET)
        output: QueryRequestOutput | Unset
        if isinstance(_output, Unset):
            output = UNSET
        else:
            output = QueryRequestOutput(_output)

        prefix = d.pop("prefix", UNSET)

        delimiter = d.pop("delimiter", UNSET)

        query_request = cls(
            pattern=pattern,
            mode=(QueryRequestMode.REGEX if isinstance(mode, Unset) else mode),
            case_sensitive=(True if isinstance(case_sensitive, Unset) else case_sensitive),
            whole_word=(False if isinstance(whole_word, Unset) else whole_word),
            multiline=(False if isinstance(multiline, Unset) else multiline),
            filter_=(None if isinstance(filter_, Unset) else filter_),
            record_filter=(None if isinstance(record_filter, Unset) else record_filter),
            select=(None if isinstance(select, Unset) else select),
            lines_before=(0 if isinstance(lines_before, Unset) else lines_before),
            lines_after=(0 if isinstance(lines_after, Unset) else lines_after),
            output=(QueryRequestOutput.MATCHES if isinstance(output, Unset) else output),
            prefix=(None if isinstance(prefix, Unset) else prefix),
            delimiter=(None if isinstance(delimiter, Unset) else delimiter),
        )

        return query_request
