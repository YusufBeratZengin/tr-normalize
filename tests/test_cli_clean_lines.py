from __future__ import annotations

import queue
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import IO

import pytest

from tr_normalize import cli as cli_module

RunModuleCli = Callable[[Sequence[str], bytes], subprocess.CompletedProcess[bytes]]

ROOT = Path(__file__).resolve().parent.parent
NOT_UTF8 = b"tr-normalize: error: stdin is not valid UTF-8; recode the input as UTF-8 and retry.\n"
TEXT_ARGS_CONFLICT = (
    b"tr-normalize: error: --lines reads stdin; remove the text arguments and redirect input.\n"
)
KEEP_NEWLINES_CONFLICT = (
    b"tr-normalize: error: --lines cannot be combined with --keep-newlines; choose one mode.\n"
)


class _ChunkedBuffer:
    """Binary stream that hands out the given blocks and then EOF."""

    def __init__(self, chunks: Sequence[bytes]) -> None:
        self._chunks = list(chunks)

    def read1(self, size: int = -1) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""


class _ChunkedStdin:
    def __init__(self, chunks: Sequence[bytes]) -> None:
        self.buffer = _ChunkedBuffer(chunks)


def _read_line(stream: IO[bytes], timeout: float) -> bytes:
    result: queue.Queue[bytes] = queue.Queue()

    def read() -> None:
        result.put(stream.readline())

    threading.Thread(target=read, daemon=True).start()
    try:
        return result.get(timeout=timeout)
    except queue.Empty:
        raise AssertionError("expected a cleaned record while stdin was still open") from None


def test_clean_lines_record_bytes(
    monkeypatch: pytest.MonkeyPatch, run_module_cli: RunModuleCli
) -> None:
    empty = run_module_cli(["clean", "--lines"], b"")
    assert (empty.returncode, empty.stdout, empty.stderr) == (0, b"", b"")

    blanks = run_module_cli(["clean", "--lines"], b"\n\n")
    assert (blanks.returncode, blanks.stdout, blanks.stderr) == (0, b"\n\n", b"")

    mixed = run_module_cli(["clean", "--lines"], b"a\r\nb\rc\n d")
    assert (mixed.returncode, mixed.stdout, mixed.stderr) == (0, b"a\nb\nc\nd\n", b"")

    unicode = run_module_cli(["clean", "--lines"], "I\u0307zmir\u00a0\u2028bahar\n".encode())
    assert (unicode.returncode, unicode.stdout, unicode.stderr) == (
        0,
        "İzmir bahar\n".encode(),
        b"",
    )

    # CR ends a record at a block boundary; the LF that opens the next block is swallowed.
    monkeypatch.setattr(sys, "stdin", _ChunkedStdin([b"a\r", b"\nb\r\n"]))
    assert list(cli_module._iter_stdin_records()) == ["a", "b"]

    # A multi-byte character split across blocks is still one record.
    monkeypatch.setattr(sys, "stdin", _ChunkedStdin([b"\xc4", b"\xb0zmir\n"]))
    assert list(cli_module._iter_stdin_records()) == ["İzmir"]


def test_clean_lines_options(run_module_cli: RunModuleCli) -> None:
    help_result = run_module_cli(["clean", "--help"], b"")
    assert help_result.returncode == 0
    assert b"--lines" in help_result.stdout
    assert b"standard input" in help_result.stdout

    no_quotes = run_module_cli(["clean", "--lines", "--no-quotes"], "“I\u0307yi”".encode())
    assert (no_quotes.returncode, no_quotes.stdout, no_quotes.stderr) == (
        0,
        "“İyi”\n".encode(),
        b"",
    )

    cases = [
        (["clean", "--lines", "metin"], TEXT_ARGS_CONFLICT),
        (["clean", "--lines", ""], TEXT_ARGS_CONFLICT),
        (["clean", "--lines", "--keep-newlines"], KEEP_NEWLINES_CONFLICT),
    ]
    for args, message in cases:
        result = run_module_cli(args, b"")
        assert (result.returncode, result.stdout) == (2, b""), args
        assert result.stderr.replace(b"\r\n", b"\n") == message, args


def test_clean_lines_streams_before_decode_error(
    cli_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    process = subprocess.Popen(
        [sys.executable, "-m", "tr_normalize", "clean", "--lines"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=cli_env,
    )
    try:
        assert process.stdin is not None
        assert process.stdout is not None
        assert process.stderr is not None
        process.stdin.write(b"a\n")
        process.stdin.flush()
        assert _read_line(process.stdout, timeout=20) == b"a\n"
        process.stdin.write(b"\xff\n")
        process.stdin.flush()
        process.stdin.close()
        rest = process.stdout.read()
        stderr = process.stderr.read()
        code = process.wait(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=30)

    assert (code, rest, stderr.replace(b"\r\n", b"\n")) == (2, b"", NOT_UTF8)
    assert b"Traceback" not in stderr

    # The same block holds a valid record, then a broken one decoded on its own.
    monkeypatch.setattr(sys, "stdin", _ChunkedStdin([b"a\n\xff\n"]))
    records = cli_module._iter_stdin_records()
    assert next(records) == "a"
    with pytest.raises(UnicodeDecodeError):
        next(records)


def test_readme_clean_lines_example(run_module_cli: RunModuleCli) -> None:
    record_bytes = (ROOT / "examples" / "records.txt").read_bytes()
    result = run_module_cli(["clean", "--lines"], record_bytes)
    expected = '"İyi günler"\n\nçay\n'.encode()
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, b"")

    for name in ("README.md", "README.tr.md"):
        documented = (ROOT / name).read_text(encoding="utf-8")
        assert '"İyi günler"\n\nçay\n' in documented, name
