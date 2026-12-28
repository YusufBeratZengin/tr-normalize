from __future__ import annotations

import io
import subprocess
import sys
from collections.abc import Callable, Sequence

import pytest

from tr_normalize.cli import main

RunModuleCli = Callable[[Sequence[str], bytes], subprocess.CompletedProcess[bytes]]

NOT_UTF8 = b"tr-normalize: error: stdin is not valid UTF-8; recode the input as UTF-8 and retry.\n"


def test_cli_empty_stdin_has_no_phantom_records(run_module_cli: RunModuleCli) -> None:
    for command in ("sort", "slug"):
        empty = run_module_cli([command], b"")
        assert (empty.returncode, empty.stdout, empty.stderr) == (0, b"", b""), command
        one_line = run_module_cli([command], b"\n")
        assert (one_line.returncode, one_line.stdout, one_line.stderr) == (0, b"\n", b""), command
    explicit_empty_arg = run_module_cli(["slug", ""], b"")
    assert (explicit_empty_arg.returncode, explicit_empty_arg.stdout) == (0, b"\n")


def test_cli_stdin_crlf_decoded_as_utf8(run_module_cli: RunModuleCli) -> None:
    result = run_module_cli(["lower"], "IĞDIR\r\nİZMİR\r\n".encode())
    assert result.returncode == 0
    line_sep = b"\n" if sys.platform == "win32" else b"\r\n"
    assert result.stdout == b"\xc4\xb1\xc4\x9fd\xc4\xb1r" + line_sep + b"izmir" + line_sep
    assert result.stderr == b""


def test_cli_bulk_stdin_preserves_native_newline_policy(run_module_cli: RunModuleCli) -> None:
    lf = run_module_cli(["lower"], b"A\n")
    assert (lf.returncode, lf.stdout, lf.stderr) == (0, b"a\n", b"")

    native_cr = b"a\n" if sys.platform == "win32" else b"a\r"
    cr = run_module_cli(["lower"], b"A\r")
    assert (cr.returncode, cr.stdout, cr.stderr) == (0, native_cr, b"")

    broken = run_module_cli(["lower"], b"A\r\n\xff")
    assert broken.returncode == 2
    assert broken.stdout == b""
    assert broken.stderr.replace(b"\r\n", b"\n") == NOT_UTF8
    assert b"Traceback" not in broken.stderr


def test_cli_rejects_invalid_utf8_stdin(run_module_cli: RunModuleCli) -> None:
    for command in ("lower", "upper", "title", "casefold", "ascii", "clean", "sort", "slug"):
        result = run_module_cli([command], b"\xff")
        assert result.returncode == 2, command
        assert result.stdout == b"", command
        assert result.stderr.replace(b"\r\n", b"\n") == NOT_UTF8, command
        assert b"Traceback" not in result.stderr, command


class _FailingStdin(io.StringIO):
    def __init__(self, exc: OSError) -> None:
        super().__init__("")
        self._exc = exc

    def read(self, size: int | None = -1) -> str:
        raise self._exc


class _FailingBuffer(io.BytesIO):
    def __init__(self, exc: OSError) -> None:
        super().__init__(b"")
        self._exc = exc

    def read1(self, size: int | None = -1) -> bytes:
        raise self._exc


class _FailingBinaryStdin:
    def __init__(self, exc: OSError) -> None:
        self.buffer = _FailingBuffer(exc)


READ_ERROR_CASES = [
    (
        FileNotFoundError(2, "No such file or directory"),
        "stdin source not found; check the input redirection and retry.",
    ),
    (
        IsADirectoryError(21, "Is a directory"),
        "stdin source is a directory; redirect a regular file instead.",
    ),
    (
        PermissionError(13, "Permission denied"),
        "permission denied reading stdin; check read permissions and retry.",
    ),
    (
        OSError(5, "Input/output error"),
        "cannot read stdin; check the input stream and retry.",
    ),
]


@pytest.mark.parametrize(("exc", "diagnosis"), READ_ERROR_CASES)
def test_cli_reports_stdin_read_errors(
    exc: OSError,
    diagnosis: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", _FailingStdin(exc))
    code = main(["sort"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err == f"tr-normalize: error: {diagnosis}\n"


@pytest.mark.parametrize(("exc", "diagnosis"), READ_ERROR_CASES)
def test_clean_lines_reports_stdin_read_errors(
    exc: OSError,
    diagnosis: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", _FailingBinaryStdin(exc))
    code = main(["clean", "--lines"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err == f"tr-normalize: error: {diagnosis}\n"
