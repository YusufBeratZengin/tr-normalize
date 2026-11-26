"""Command line interface: ``tr-normalize <command> [text...]``."""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import TextIO, cast

from . import __version__
from .case import tr_casefold, tr_lower, tr_title, tr_upper
from .fold import to_ascii
from .slug import tr_slugify
from .sort import tr_sorted
from .text import normalize, normalize_lines

_BLOCK_SIZE = 65536

_SIMPLE: dict[str, Callable[[str], str]] = {
    "lower": tr_lower,
    "upper": tr_upper,
    "title": tr_title,
    "casefold": tr_casefold,
    "ascii": to_ascii,
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tr-normalize",
        description="Turkish-aware case conversion, sorting, ASCII folding and text cleanup. "
        "Reads the text arguments, or standard input when none are given.",
    )
    parser.add_argument("--version", action="version", version=f"tr-normalize {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(name: str, help_text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text, description=help_text)
        p.add_argument("text", nargs="*", help="text to process (default: read standard input)")
        return p

    add("lower", "lowercase (I -> ı, İ -> i)")
    add("upper", "uppercase (i -> İ, ı -> I)")
    add("title", "title case (istanbul'da -> İstanbul'da)")
    add("casefold", "caseless form for comparisons")
    add("ascii", "fold ç ğ ı ö ş ü to c g i o s u")
    slug = add("slug", "make a URL slug (one per input line)")
    slug.add_argument("--sep", default="-", help="separator (default: -)")
    slug.add_argument("--max-length", type=int, default=None, help="maximum slug length")
    clean = add("clean", "NFC, straight quotes and apostrophes, tidy whitespace")
    clean.add_argument("--keep-newlines", action="store_true", help="keep line breaks")
    clean.add_argument("--no-quotes", action="store_true", help="leave quotes untouched")
    clean.add_argument(
        "--lines",
        action="store_true",
        help="clean standard input one record per line without loading the whole file "
        "or waiting for EOF (cannot be combined with text arguments or --keep-newlines)",
    )
    srt = add("sort", "sort lines in Turkish alphabetical order")
    srt.add_argument("-r", "--reverse", action="store_true", help="reverse order")
    srt.add_argument("-u", "--unique", action="store_true", help="drop repeated lines")
    return parser


def _utf8_stdin() -> TextIO:
    stream = sys.stdin
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="strict")
    return stream


def _iter_stdin_records() -> Iterator[str]:
    """Yield records from real stdin, split only on LF, CRLF and CR."""
    stream = cast(io.BufferedReader, getattr(sys.stdin, "buffer", sys.stdin))
    pending = b""
    skip_lf = False
    while True:
        block = stream.read1(_BLOCK_SIZE)
        if not block:
            break
        if skip_lf and block.startswith(b"\n"):
            block = block[1:]
        skip_lf = False
        data = pending + block
        start = 0
        position = 0
        while position < len(data):
            byte = data[position]
            if byte == 0x0A:
                yield data[start:position].decode("utf-8")
                start = position + 1
            elif byte == 0x0D:
                yield data[start:position].decode("utf-8")
                if position + 1 == len(data):
                    skip_lf = True
                elif data[position + 1] == 0x0A:
                    position += 1
                start = position + 1
            position += 1
        pending = data[start:]
    if pending:
        yield pending.decode("utf-8")


def _clean_lines(records: Iterable[str], *, quotes: bool) -> int:
    """Write one cleaned line per record, flushing before the next record is pulled."""
    cleaned = normalize_lines(records, quotes=quotes)
    stream = _utf8_stdout()
    while True:
        try:
            record = next(cleaned)
        except StopIteration:
            return 0
        except (UnicodeDecodeError, OSError) as exc:
            return _stdin_error(exc)
        stream.write(f"{record}\n")
        stream.flush()


def _error(message: str) -> None:
    sys.stderr.write(f"tr-normalize: error: {message}\n")


def _stdin_error(exc: UnicodeDecodeError | OSError) -> int:
    if isinstance(exc, UnicodeDecodeError):
        message = "stdin is not valid UTF-8; recode the input as UTF-8 and retry."
    elif isinstance(exc, FileNotFoundError):
        message = "stdin source not found; check the input redirection and retry."
    elif isinstance(exc, IsADirectoryError):
        message = "stdin source is a directory; redirect a regular file instead."
    elif isinstance(exc, PermissionError):
        message = "permission denied reading stdin; check read permissions and retry."
    else:
        message = "cannot read stdin; check the input stream and retry."
    _error(message)
    return 2


def _write(text: str) -> None:
    _utf8_stdout().write(text)


def _utf8_stdout() -> TextIO:
    stream = sys.stdout
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", newline="\n")
    return stream


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""
    args = _build_parser().parse_args(argv)
    command: str = args.command
    if command == "clean" and args.lines:
        if args.keep_newlines:
            _error("--lines cannot be combined with --keep-newlines; choose one mode.")
            return 2
        if args.text:
            _error("--lines reads stdin; remove the text arguments and redirect input.")
            return 2
        return _clean_lines(_iter_stdin_records(), quotes=not args.no_quotes)
    from_args = bool(args.text)
    if from_args:
        raw = " ".join(args.text)
    else:
        try:
            raw = _utf8_stdin().read()
        except (UnicodeDecodeError, OSError) as exc:
            return _stdin_error(exc)
        if raw == "" and command in ("sort", "slug"):
            return 0

    if command in _SIMPLE:
        result = _SIMPLE[command](raw)
    elif command == "slug":
        lines = [raw] if from_args else raw.splitlines()
        result = "\n".join(
            tr_slugify(line, separator=args.sep, max_length=args.max_length) for line in lines
        )
        from_args = True  # always end with one newline
    elif command == "clean":
        result = normalize(raw, quotes=not args.no_quotes, keep_newlines=args.keep_newlines)
    else:  # sort
        lines = raw.splitlines()
        if args.unique:
            lines = list(dict.fromkeys(lines))
        result = "\n".join(tr_sorted(lines, reverse=args.reverse))
        from_args = True

    if (from_args or raw.endswith("\n")) and not result.endswith("\n"):
        result += "\n"
    _write(result)
    return 0
