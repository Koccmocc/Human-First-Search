"""Stream a crawler JSONL file into one atomic storage transaction."""

import json
from os import PathLike
from pathlib import Path

from .store import PageStore


class CorpusImportError(ValueError):
    """An invalid record with its physical source line, starting at one."""

    def __init__(self, source: Path, line_number: int, reason: str):
        self.source = source
        self.line_number = line_number
        super().__init__(f"{source}:{line_number}: {reason}")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise ValueError(f"Non-finite JSON number: {value}")


def import_jsonl(store: PageStore, source: str | PathLike[str]) -> int:
    """Save all records or roll back the file; return the input record count.

    UTF-8 without a BOM is required. Each physical line must contain one object;
    blank lines, duplicate fields and non-finite numbers are rejected. LF/CRLF
    and a final line without a newline are accepted. Repeated page IDs use the
    store's last-record-wins policy; pages absent from this file remain intact.
    The caller owns the store. Only the current record is held in memory.
    """
    source = Path(source)
    line_number = 0
    with source.open("rb") as stream:
        def records():
            nonlocal line_number
            # Binary iteration avoids a text decoder reporting later bad bytes
            # while reading ahead across otherwise valid physical lines.
            for line_number, raw in enumerate(stream, start=1):
                record = json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=_unique_object,
                    parse_constant=_reject_constant,
                )
                if not isinstance(record, dict):
                    raise ValueError("Each JSONL line must contain an object")
                yield record

        try:
            return store.upsert_many(records())
        except (ValueError, TypeError) as error:
            # Storage validation happens after yield, so attach its line here.
            raise CorpusImportError(source, line_number, str(error)) from error
