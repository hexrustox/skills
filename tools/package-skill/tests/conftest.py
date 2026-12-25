"""Shared fixtures and helpers for package-skill CLI tests."""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from package_skill.cli import main

SCRIPT = Path(sys.executable).with_name("package-skill")
CliRunner = Callable[..., subprocess.CompletedProcess[str]]


def _run_in_process_cli(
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


def _run_installed_cli(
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


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def source(root: Path) -> Path:
    source = root / "src" / "my-skill"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("manifest\n", encoding="utf-8")
    return source


@pytest.fixture
def outside_directory(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("outside")


@pytest.fixture
def outside_skill(outside_directory: Path) -> Path:
    outside_skill = outside_directory / "my-skill"
    outside_skill.mkdir()
    (outside_skill / "SKILL.md").write_text("manifest\n", encoding="utf-8")
    return outside_skill


def _populate_runtime(source: Path) -> None:
    (source / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (source / "notes.txt").write_text("loose\n", encoding="utf-8")
    (source / "tests").mkdir()
    (source / "tests" / "case.md").write_text("case\n", encoding="utf-8")
    (source / "unknown").mkdir()
    (source / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
    (source / "references").mkdir()
    (source / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (source / "scripts").mkdir()
    (source / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")


@pytest.fixture
def populate_runtime() -> Callable[[Path], None]:
    return _populate_runtime


@pytest.fixture(
    params=[
        pytest.param(_run_in_process_cli, id="in-process"),
        pytest.param(_run_installed_cli, id="installed"),
    ]
)
def run_package_cli(
    request: pytest.FixtureRequest,
    root: Path,
) -> CliRunner:
    runner: CliRunner = request.param

    def run(*arguments: str) -> subprocess.CompletedProcess[str]:
        return runner(*arguments, cwd=root)

    return run


@pytest.fixture
def run_package_cli_in_process(root: Path) -> CliRunner:
    def run(*arguments: str) -> subprocess.CompletedProcess[str]:
        return _run_in_process_cli(*arguments, cwd=root)

    return run
