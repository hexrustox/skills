"""Tests for probe preparation through its public interface."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import opencode_adapter
import pytest
from description_trigger.probe import (
    Probe,
    ProbeError,
    create_probe,
    create_run_root,
    probe_profile,
    run_probe,
)
from opencode_adapter import OpenCodeError, PermissionProfile
from skill_repeats import PlannedRepeat, plan_repeats
from skill_staging import StagingError


def test_create_run_root_uses_the_native_tempdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DESCRIPTION_TRIGGER_PROBE_ROOT", raising=False)

    with mock.patch(
        "description_trigger.probe.tempfile.gettempdir", return_value=str(tmp_path)
    ):
        run_root = create_run_root()

    assert run_root.parent == tmp_path
    assert run_root.name.startswith("run-")


def test_create_run_root_uses_the_explicit_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    override = tmp_path / "override"
    monkeypatch.setenv("DESCRIPTION_TRIGGER_PROBE_ROOT", str(override))

    with mock.patch(
        "description_trigger.probe.tempfile.gettempdir",
        return_value=str(tmp_path / "native"),
    ):
        run_root = create_run_root()

    assert run_root.parent == override
    assert run_root.name.startswith("run-")


def test_profile_allows_only_the_target_skill() -> None:
    profile = probe_profile("my-skill", Path("/tmp/probe"))

    assert profile.allows("skill", "my-skill")
    assert not profile.allows("skill", "other-skill")


@pytest.mark.parametrize(
    ("action", "path"),
    [
        pytest.param(action, path, id=f"action={action},path={path}")
        for action in ("read", "edit", "glob", "grep")
        for path in (
            "SKILL.md",
            ".opencode/skills/my-skill/SKILL.md",
            ".opencode/opencode.json",
            "../outside.txt",
            "/etc/passwd",
        )
    ],
)
def test_profile_denies_other_actions_and_paths(action: str, path: str) -> None:
    profile = probe_profile("my-skill", Path("/tmp/probe"))

    assert not profile.allows(action, path)


def test_create_probe_copies_the_target_skill(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
    probe_directory: Path,
) -> None:
    create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    assert (
        probe_directory / ".opencode" / "skills" / "my-skill" / "SKILL.md"
    ).is_file()
    assert (probe_directory / ".opencode" / "opencode.json").is_file()


def test_create_probe_uses_the_planned_repeat_directory_name(
    probe_skill: Path,
    probe_run_root: Path,
) -> None:
    planned = plan_repeats(["probe"], repeats=2).entries[1]

    probe = create_probe(probe_skill, "my-skill", probe_run_root, planned)

    assert planned.repeat == 2
    assert probe.directory == probe_run_root / "probe-2"
    assert probe.directory.is_dir()


def test_create_probe_stages_only_runtime_skill_contents(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
    probe_directory: Path,
) -> None:
    (probe_skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (probe_skill / "tests").mkdir()
    (probe_skill / "tests" / "cases.json").write_text("{}", encoding="utf-8")
    (probe_skill / "loose.txt").write_text("loose\n", encoding="utf-8")
    (probe_skill / "unknown").mkdir()
    (probe_skill / "unknown" / "file.txt").write_text("unknown\n", encoding="utf-8")
    for directory in ("references", "scripts", "assets", "agents"):
        (probe_skill / directory).mkdir()
    (probe_skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (probe_skill / "references" / "guide.md").chmod(0o640)
    (probe_skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (probe_skill / "scripts" / "run.sh").chmod(0o755)
    (probe_skill / "assets" / "logo.svg").write_text("<svg/>", encoding="utf-8")
    (probe_skill / "agents" / "reviewer.md").write_text("agent\n", encoding="utf-8")

    create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    target = probe_directory / ".opencode" / "skills" / "my-skill"
    assert sorted(path.name for path in target.iterdir()) == [
        "SKILL.md",
        "agents",
        "assets",
        "references",
        "scripts",
    ]
    assert (target / "references" / "guide.md").read_text(encoding="utf-8") == "guide\n"
    assert (target / "scripts" / "run.sh").stat().st_mode & 0o777 == 0o755
    assert (target / "references" / "guide.md").stat().st_mode & 0o777 == 0o640


def test_create_probe_staging_rejection_carries_probe_context(
    tmp_path: Path,
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
    probe_directory: Path,
) -> None:
    external = tmp_path / "outside"
    external.mkdir()
    (probe_skill / "references").symlink_to(external)

    with pytest.raises(ProbeError) as caught:
        create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    assert (
        str(caught.value)
        == f"skill runtime resource must not be a symlink: {probe_skill / 'references'}"
    )
    assert isinstance(caught.value.__cause__, StagingError)
    probe = caught.value.probe
    assert probe is not None
    assert probe.directory == probe_directory
    assert probe.role is None
    assert probe.transcript_path == probe_directory / "transcript.jsonl"
    assert probe.stderr_path == probe_directory / "stderr.txt"


def test_create_probe_staging_filesystem_failure_carries_probe_context(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
    probe_directory: Path,
) -> None:
    with (
        mock.patch("skill_staging.shutil.copy2", side_effect=OSError("disk full")),
        pytest.raises(ProbeError) as caught,
    ):
        create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    assert f"could not prepare probe directory {probe_directory}:" in str(caught.value)
    assert "disk full" in str(caught.value)
    assert isinstance(caught.value.__cause__, OSError)
    probe = caught.value.probe
    assert probe is not None
    assert probe.directory == probe_directory
    assert probe.role is None


def test_create_probe_configures_only_the_target_skill(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
    probe_directory: Path,
) -> None:
    profiles = []
    original = opencode_adapter.prepare_role

    def capture_prepare(
        prefix: str,
        description: str,
        working_directory: Path,
        profile: PermissionProfile,
    ) -> opencode_adapter.Role:
        role = original(prefix, description, working_directory, profile)
        profiles.append((prefix, description, working_directory, profile, role))
        return role

    with mock.patch.object(
        opencode_adapter, "prepare_role", side_effect=capture_prepare
    ):
        probe = create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    assert len(profiles) == 1
    prefix, description, directory, profile, role = profiles[0]
    assert prefix == "description-trigger-probe"
    assert description == "Isolated description-trigger probe."
    assert directory == probe_directory
    assert profile.allows("skill", "my-skill")
    assert not profile.allows("skill", "other-skill")
    assert not profile.allows("read", "SKILL.md")
    assert isinstance(probe, Probe)
    assert isinstance(probe.role, opencode_adapter.Role)
    assert probe.role == role
    assert role.working_directory == probe_directory
    assert role.agent_name.startswith("description-trigger-probe-")


def test_prepare_role_failure_carries_probe_context(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
    probe_directory: Path,
) -> None:
    with (
        mock.patch.object(
            opencode_adapter,
            "prepare_role",
            side_effect=OpenCodeError("blocked config"),
        ),
        pytest.raises(ProbeError) as caught,
    ):
        create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    assert str(caught.value) == "blocked config"
    assert isinstance(caught.value.__cause__, OpenCodeError)
    probe = caught.value.probe
    assert probe is not None
    assert probe.directory == probe_directory
    assert probe.role is None
    assert probe.transcript_path == probe_directory / "transcript.jsonl"
    assert probe.stderr_path == probe_directory / "stderr.txt"


def test_run_role_failure_carries_probe_context(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
) -> None:
    probe = create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)

    with (
        mock.patch.object(
            opencode_adapter,
            "run_role",
            side_effect=OpenCodeError("blocked run"),
        ) as run_role,
        pytest.raises(ProbeError) as caught,
    ):
        run_probe(probe, "prompt", "test/model", timeout=None)

    assert str(caught.value) == "blocked run"
    assert isinstance(caught.value.__cause__, OpenCodeError)
    assert caught.value.probe is probe
    role = probe.role
    assert role is not None
    run_role.assert_called_once_with(
        role,
        "prompt",
        "test/model",
        None,
        standalone=False,
    )
    assert not probe.transcript_path.exists()
    assert not probe.stderr_path.exists()


def test_run_probe_retains_transcript_and_stderr(
    probe_skill: Path,
    probe_run_root: Path,
    probe_planned: PlannedRepeat,
) -> None:
    probe = create_probe(probe_skill, "my-skill", probe_run_root, probe_planned)
    outcome = opencode_adapter.RoleRun(
        returncode=1,
        stdout="transcript line\n",
        stderr="probe note\n",
        timeout=None,
    )

    with mock.patch.object(
        opencode_adapter, "run_role", return_value=outcome
    ) as run_role:
        result = run_probe(
            probe,
            "prompt",
            "test/model",
            timeout=None,
            standalone=True,
        )

    assert result is outcome
    role = probe.role
    assert role is not None
    run_role.assert_called_once_with(
        role,
        "prompt",
        "test/model",
        None,
        standalone=True,
    )
    assert probe.transcript_path.read_text(encoding="utf-8") == "transcript line\n"
    assert probe.stderr_path.read_text(encoding="utf-8") == "probe note\n"
