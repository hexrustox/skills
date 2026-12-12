"""Shared helpers for CLI subprocess tests."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(sys.executable).with_name("skill-evaluation")


def run_cli(
    *arguments: str | Path,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the installed console script and capture its output."""
    return subprocess.run(
        [str(SCRIPT), *(str(argument) for argument in arguments)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def fake_opencode_environment(directory: Path) -> tuple[Path, dict[str, str]]:
    """Put an OpenCode replacement on PATH that records any launch."""
    marker = directory / "opencode-was-launched"
    bin_directory = directory / "bin"
    bin_directory.mkdir()
    fake_opencode = bin_directory / "opencode"
    fake_opencode.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    fake_opencode.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_directory}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    return marker, env
