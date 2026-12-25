"""Direct tests at the OpenCode adapter public interface and read_version seam."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import opencode_adapter
import pytest
from opencode_adapter import OpenCodeError, read_version


@pytest.mark.parametrize("retired", ["run", "write_agent_config"])
def test_raw_launch_and_config_writing_entry_points_are_retired(
    retired: str,
) -> None:
    assert not hasattr(opencode_adapter, retired)
    assert retired not in opencode_adapter.__all__


@pytest.mark.parametrize("retired", ["TranscriptFacts", "read_transcript"])
def test_transcript_facts_entry_points_are_retired(retired: str) -> None:
    assert not hasattr(opencode_adapter, retired)
    assert retired not in opencode_adapter.__all__


def test_processrun_record_is_retired() -> None:
    assert not hasattr(opencode_adapter, "ProcessRun")
    assert "ProcessRun" not in opencode_adapter.__all__


@pytest.mark.parametrize(
    "public",
    [
        "OpenCodeError",
        "OpenCodeRunOutcome",
        "OtherSkillCall",
        "PermissionProfile",
        "Role",
        "RoleRun",
        "TargetCallResult",
        "Termination",
        "TimeoutObservation",
        "format_timeout",
        "interpret_run",
        "prepare_role",
        "read_version",
        "run_role",
    ],
)
def test_version_outcome_and_permission_interfaces_remain_public(
    public: str,
) -> None:
    assert hasattr(opencode_adapter, public)
    assert public in opencode_adapter.__all__


def test_read_version_prefers_trimmed_stdout(
    use_environment: Callable[..., None],
) -> None:
    use_environment(
        FAKE_OPENCODE_VERSION_STDOUT="  fake-opencode 1.2.3\n",
        FAKE_OPENCODE_VERSION_STDERR="stderr noise\n",
    )

    assert read_version() == "fake-opencode 1.2.3"


def test_read_version_falls_back_to_trimmed_stderr(
    use_environment: Callable[..., None],
) -> None:
    use_environment(
        FAKE_OPENCODE_VERSION_STDOUT="  \n",
        FAKE_OPENCODE_VERSION_STDERR="  fallback 4.5.6\n",
    )

    assert read_version() == "fallback 4.5.6"


def test_read_version_rejects_nonzero_exit(
    use_environment: Callable[..., None],
) -> None:
    use_environment(
        FAKE_OPENCODE_VERSION_STDERR="unsupported environment\n",
        FAKE_OPENCODE_VERSION_EXIT="7",
    )

    with pytest.raises(OpenCodeError) as caught:
        read_version()

    assert "7" in str(caught.value)
    assert "unsupported environment" in str(caught.value)


def test_read_version_rejects_empty_output(
    use_environment: Callable[..., None],
) -> None:
    use_environment(
        FAKE_OPENCODE_VERSION_STDOUT=" \n",
        FAKE_OPENCODE_VERSION_STDERR="\n",
    )

    with pytest.raises(OpenCodeError):
        read_version()


def test_read_version_rejects_missing_executable(
    tmp_path: Path,
    use_environment: Callable[..., None],
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    use_environment(PATH=str(empty))

    with pytest.raises(OpenCodeError):
        read_version()
