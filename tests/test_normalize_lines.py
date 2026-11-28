from __future__ import annotations

from collections.abc import Iterator

import pytest

import tr_normalize

NBSP = "\u00a0"


class TrackingSource:
    """Iterable that counts how many times the consumer asks for a record."""

    def __init__(self, records: list[str]) -> None:
        self._records: Iterator[str] = iter(records)
        self.pulls = 0

    def __iter__(self) -> Iterator[str]:
        return self

    def __next__(self) -> str:
        self.pulls += 1
        return next(self._records)


def test_normalize_lines_preserves_blank_records() -> None:
    records = ["", "\r\n", "\t", f" {NBSP} ", "  çay  \n", "\u200b"]
    result = list(tr_normalize.normalize_lines(records))

    assert result == ["", "", "", "", "çay", ""]
    assert len(result) == len(records)
    assert list(tr_normalize.normalize_lines([])) == []


def test_normalize_lines_is_lazy() -> None:
    source = TrackingSource(["a\n", "b\n", "c\n"])
    cleaned = tr_normalize.normalize_lines(source)

    assert source.pulls == 0
    assert next(cleaned) == "a"
    assert source.pulls == 1
    assert next(cleaned) == "b"
    assert source.pulls == 2


def test_normalize_lines_quotes_unicode_and_line_endings() -> None:
    assert list(tr_normalize.normalize_lines(["  “çay”  \n"])) == ['"çay"']
    assert list(tr_normalize.normalize_lines(["  “çay”  \r\n"], quotes=False)) == ["“çay”"]
    assert list(tr_normalize.normalize_lines(["I\u0307zmir’de\u2028bahar\r"], quotes=False)) == [
        "İzmir’de bahar"
    ]
    assert list(tr_normalize.normalize_lines(["a\r\n"])) == ["a"]


def test_normalize_lines_rejects_non_records() -> None:
    with pytest.raises(TypeError, match="str"):
        next(tr_normalize.normalize_lines("a\nb"))
    with pytest.raises(TypeError, match="str"):
        next(tr_normalize.normalize_lines(b"a\n"))  # type: ignore[arg-type]

    bad_record = tr_normalize.normalize_lines(["ok", 5])  # type: ignore[list-item]
    assert next(bad_record) == "ok"
    with pytest.raises(TypeError, match="str"):
        next(bad_record)

    embedded = tr_normalize.normalize_lines(["a\nb"])
    with pytest.raises(ValueError, match="line break"):
        next(embedded)
