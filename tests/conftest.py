from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

import tr_normalize

_SRC = Path(tr_normalize.__file__).resolve().parent.parent


@pytest.fixture
def cli_env() -> dict[str, str]:
    """Environment for a real ``python -m tr_normalize`` subprocess."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(_SRC)
    env["PYTHONIOENCODING"] = "cp1252:replace"
    return env


@pytest.fixture
def run_module_cli(
    cli_env: dict[str, str],
) -> Callable[[Sequence[str], bytes], subprocess.CompletedProcess[bytes]]:
    """Run ``python -m tr_normalize`` as a real subprocess with piped bytes stdin."""

    def run(args: Sequence[str], input_bytes: bytes) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-m", "tr_normalize", *args],
            input=input_bytes,
            capture_output=True,
            env=cli_env,
            check=False,
            timeout=60,
        )

    return run
