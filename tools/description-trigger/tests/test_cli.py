"""Smoke tests for the installed console script."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path


def test_help_runs_from_outside_the_project(
    tmp_path: Path,
    cli_script: Path,
    run_installed_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    assert cli_script.is_file(), "missing console script"

    result = run_installed_cli("--help", cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert "usage: description-trigger" in result.stdout
