"""Direct public-interface tests for OpenCode adapter role preparation and runs."""

from __future__ import annotations

import json
import os
import re
import signal
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from opencode_adapter import (
    OpenCodeError,
    PermissionProfile,
    Role,
    RoleRun,
    Termination,
    TimeoutObservation,
    format_timeout,
    prepare_role,
    run_role,
)


def profile_for(directory: Path) -> PermissionProfile:
    profile = PermissionProfile(directory)
    profile.allow_directory("read", ".")
    profile.allow_file("edit", "output.md")
    return profile


@pytest.fixture
def prepared_role(work_directory: Path) -> Role:
    return prepare_role(
        "test-role",
        "Isolated test role.",
        work_directory,
        profile_for(work_directory),
    )


def test_prepare_role_writes_agent_config_and_returns_prepared_role(
    work_directory: Path,
) -> None:
    role = prepare_role(
        "test-role",
        "Isolated test role.",
        work_directory,
        profile_for(work_directory),
    )

    assert re.search(r"^test-role-[0-9a-f]{32}$", role.agent_name)
    assert role.working_directory == work_directory
    config_path = work_directory / ".opencode" / "opencode.json"
    document = json.loads(config_path.read_text(encoding="utf-8"))
    assert document["$schema"] == "https://opencode.ai/config.json"
    assert list(document["agents"]) == [role.agent_name]
    definition = document["agents"][role.agent_name]
    assert definition["description"] == "Isolated test role."
    assert definition["mode"] == "all"
    assert definition["permissions"] == [
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "read", "resource": "*", "effect": "allow"},
        {"action": "read", "resource": f"{work_directory}/*", "effect": "allow"},
        {"action": "edit", "resource": "output.md", "effect": "allow"},
        {
            "action": "edit",
            "resource": f"{work_directory}/output.md",
            "effect": "allow",
        },
    ]


def test_agent_names_use_declared_prefix_and_are_unique(tmp_path: Path) -> None:
    first_directory = tmp_path / "first"
    second_directory = tmp_path / "second"
    first_directory.mkdir()
    second_directory.mkdir()

    first = prepare_role(
        "custom-prefix",
        "First role.",
        first_directory,
        profile_for(first_directory),
    )
    second = prepare_role(
        "custom-prefix",
        "Second role.",
        second_directory,
        profile_for(second_directory),
    )

    assert first.agent_name.startswith("custom-prefix-")
    assert second.agent_name.startswith("custom-prefix-")
    assert first.agent_name != second.agent_name


def test_prepare_role_rejects_empty_prefix(work_directory: Path) -> None:
    with pytest.raises(ValueError):
        prepare_role(
            "",
            "Unnamed role.",
            work_directory,
            profile_for(work_directory),
        )


def test_prepare_role_raises_adapter_error_when_config_cannot_be_written(
    work_directory: Path,
) -> None:
    (work_directory / ".opencode").write_text(
        "not a directory",
        encoding="utf-8",
    )

    with pytest.raises(OpenCodeError) as caught:
        prepare_role(
            "test-role",
            "Blocked role.",
            work_directory,
            profile_for(work_directory),
        )

    assert isinstance(caught.value.__cause__, OSError)
    assert str(work_directory) in str(caught.value)


def test_run_role_passes_role_arguments_and_captures_outcome(
    use_environment: Callable[..., None],
    prepared_role: Role,
    work_directory: Path,
    read_capture: Callable[[], dict[str, Any]],
) -> None:
    use_environment(
        FAKE_OPENCODE_STDOUT="hello\n",
        FAKE_OPENCODE_STDERR="noise\n",
        FAKE_OPENCODE_EXIT="3",
    )
    role = prepared_role
    files_before = sorted(
        path.relative_to(work_directory) for path in work_directory.rglob("*")
    )

    result = run_role(role, "do the thing\n", "test/model", timeout=12)

    capture = read_capture()
    assert capture["arguments"] == [
        "run",
        "--format",
        "json",
        "--agent",
        role.agent_name,
        "--model",
        "test/model",
        "--archived",
    ]
    assert capture["stdin"] == "do the thing\n"
    assert capture["cwd"] == str(work_directory)
    assert capture["pwd"] == str(work_directory)
    assert capture["new_session"]
    assert isinstance(result, RoleRun)
    assert result.stdout == "hello\n"
    assert result.stderr == "noise\n"
    assert result.returncode == 3
    assert result.timeout is None
    assert not result.timed_out
    assert (
        sorted(path.relative_to(work_directory) for path in work_directory.rglob("*"))
        == files_before
    )


def test_run_role_passes_standalone_when_requested(
    use_environment: Callable[..., None],
    prepared_role: Role,
    read_capture: Callable[[], dict[str, Any]],
) -> None:
    use_environment()
    role = prepared_role

    result = run_role(role, "prompt", "test/model", standalone=True)

    assert read_capture()["arguments"][-1] == "--standalone"
    assert result.returncode == 0
    assert not result.timed_out
    assert result.timeout is None


def test_run_role_raises_adapter_error_when_opencode_cannot_be_launched(
    tmp_path: Path,
    use_environment: Callable[..., None],
    prepared_role: Role,
    work_directory: Path,
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    use_environment(PATH=str(empty))
    role = prepared_role

    with pytest.raises(OpenCodeError) as caught:
        run_role(role, "prompt", "model")

    assert str(work_directory) in str(caught.value)


def test_timeout_returns_sigterm_outcome_with_limit_and_message(
    use_environment: Callable[..., None],
    prepared_role: Role,
) -> None:
    use_environment(FAKE_OPENCODE_SLEEP="30")
    role = prepared_role

    started = time.monotonic()
    result = run_role(role, "prompt", "test/model", timeout=0.2)
    elapsed = time.monotonic() - started

    assert result.timed_out
    expected = TimeoutObservation(
        limit=0.2,
        termination=Termination.SIGTERM,
    )
    assert result.timeout == expected
    assert (
        format_timeout(expected, "probe") == "probe timed out after 0.2s; sent SIGTERM"
    )
    assert elapsed < 0.9


def test_ignored_sigterm_escalates_to_sigkill_with_escalation_detail(
    tmp_path: Path,
    use_environment: Callable[..., None],
    prepared_role: Role,
) -> None:
    marker = tmp_path / "sigterm-received"
    use_environment(
        FAKE_OPENCODE_SLEEP="30",
        FAKE_OPENCODE_IGNORE_SIGTERM="1",
        FAKE_OPENCODE_SIGTERM_MARKER=str(marker),
    )
    role = prepared_role

    started = time.monotonic()
    result = run_role(role, "prompt", "test/model", timeout=0.2)
    elapsed = time.monotonic() - started

    assert result.timed_out
    expected = TimeoutObservation(
        limit=0.2,
        termination=Termination.SIGKILL,
    )
    assert result.timeout == expected
    assert marker.is_file(), "SIGTERM was not delivered"
    assert (
        format_timeout(expected, "feedback role")
        == "feedback role timed out after 0.2s; sent SIGTERM, then SIGKILL"
    )
    assert elapsed >= 1.1
    assert elapsed < 4


def test_escaped_descendant_holding_pipes_does_not_hang_the_run(
    tmp_path: Path,
    use_environment: Callable[..., None],
    prepared_role: Role,
) -> None:
    descendant_marker = tmp_path / "descendant-pid"
    use_environment(
        FAKE_OPENCODE_SLEEP="30",
        FAKE_OPENCODE_IGNORE_SIGTERM="1",
        FAKE_OPENCODE_SPAWN_DESCENDANT="1",
        FAKE_OPENCODE_DESCENDANT_PID=str(descendant_marker),
    )
    role = prepared_role

    started = time.monotonic()
    try:
        result = run_role(role, "prompt", "test/model", timeout=0.2)
    finally:
        if descendant_marker.is_file():
            descendant = int(descendant_marker.read_text(encoding="utf-8"))
            try:
                os.kill(descendant, signal.SIGKILL)
            except ProcessLookupError:
                pass
    elapsed = time.monotonic() - started

    assert result.timed_out
    assert result.timeout == TimeoutObservation(
        limit=0.2,
        termination=Termination.SIGKILL,
    )
    assert result.stdout == ""
    assert result.stderr == ""
    assert elapsed < 5


def test_formats_whole_second_limit_without_decimal() -> None:
    timeout = TimeoutObservation(
        limit=300,
        termination=Termination.SIGTERM,
    )

    assert (
        format_timeout(timeout, "target") == "target timed out after 300s; sent SIGTERM"
    )


def test_formats_decimal_limit_and_sigkill_escalation() -> None:
    timeout = TimeoutObservation(
        limit=0.25,
        termination=Termination.SIGKILL,
    )

    assert (
        format_timeout(timeout, "grader")
        == "grader timed out after 0.25s; sent SIGTERM, then SIGKILL"
    )


def test_timed_out_cannot_be_set_independently_on_records() -> None:
    kwargs: Any = {
        "returncode": 0,
        "stdout": "",
        "stderr": "",
        "timed_out": True,
    }
    with pytest.raises(TypeError):
        RoleRun(**kwargs)
