"""Shared helpers for package-skill CLI tests."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
from pathlib import Path

from package_skill.cli import main

SCRIPT = Path(sys.executable).with_name("package-skill")


def run_cli(
    *arguments: str | Path,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the CLI in-process and capture its output."""
    argv = [str(argument) for argument in arguments]
    command = [str(SCRIPT), *argv]
    stdout = io.StringIO()
    stderr = io.StringIO()
    previous_cwd = os.getcwd()
    try:
        os.chdir(cwd)
        with (
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            try:
                returncode = main(argv)
            except SystemExit as error:
                if error.code is None:
                    returncode = 0
                elif isinstance(error.code, int):
                    returncode = error.code
                else:
                    print(error.code, file=sys.stderr)
                    returncode = 1
    finally:
        os.chdir(previous_cwd)
    return subprocess.CompletedProcess(
        command,
        returncode,
        stdout.getvalue(),
        stderr.getvalue(),
    )


def run_installed_cli(
    *arguments: str | Path,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run the installed console script and capture its output."""
    return subprocess.run(
        [str(SCRIPT), *(str(argument) for argument in arguments)],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
