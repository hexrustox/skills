"""Tests for probe preparation through its public interface."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import opencode_adapter
from description_trigger.probe import (
    Probe,
    ProbeError,
    create_probe,
    probe_profile,
    run_probe,
)
from opencode_adapter import OpenCodeError, PermissionProfile
from skill_repeats import plan_repeats
from skill_staging import StagingError


class ProbeProfileTest(unittest.TestCase):
    def test_profile_allows_only_the_target_skill(self) -> None:
        profile = probe_profile("my-skill", Path("/tmp/probe"))

        self.assertTrue(profile.allows("skill", "my-skill"))
        self.assertFalse(profile.allows("skill", "other-skill"))
        for action in ("read", "edit", "glob", "grep"):
            for path in (
                "SKILL.md",
                ".opencode/skills/my-skill/SKILL.md",
                ".opencode/opencode.json",
                "../outside.txt",
                "/etc/passwd",
            ):
                with self.subTest(action=action, path=path):
                    self.assertFalse(profile.allows(action, path))


class ProbePreparationTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.skill = self.temp / "my-skill"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("# My Skill\n", encoding="utf-8")
        self.run_root = self.temp / "run"
        self.planned = plan_repeats(["probe"]).entries[0]
        self.directory = self.run_root / "probe"

    def test_create_probe_copies_the_target_skill(self) -> None:
        create_probe(self.skill, "my-skill", self.run_root, self.planned)

        self.assertTrue(
            (
                self.directory / ".opencode" / "skills" / "my-skill" / "SKILL.md"
            ).is_file()
        )
        self.assertTrue((self.directory / ".opencode" / "opencode.json").is_file())

    def test_create_probe_uses_the_planned_repeat_directory_name(self) -> None:
        planned = plan_repeats(["probe"], repeats=2).entries[1]

        probe = create_probe(self.skill, "my-skill", self.run_root, planned)

        self.assertEqual(planned.repeat, 2)
        self.assertEqual(probe.directory, self.run_root / "probe-2")
        self.assertTrue(probe.directory.is_dir())

    def test_create_probe_stages_only_runtime_skill_contents(self) -> None:
        (self.skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (self.skill / "tests").mkdir()
        (self.skill / "tests" / "cases.json").write_text("{}", encoding="utf-8")
        (self.skill / "loose.txt").write_text("loose\n", encoding="utf-8")
        (self.skill / "unknown").mkdir()
        (self.skill / "unknown" / "file.txt").write_text("unknown\n", encoding="utf-8")
        for directory in ("references", "scripts", "assets", "agents"):
            (self.skill / directory).mkdir()
        (self.skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        (self.skill / "references" / "guide.md").chmod(0o640)
        (self.skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (self.skill / "scripts" / "run.sh").chmod(0o755)
        (self.skill / "assets" / "logo.svg").write_text("<svg/>", encoding="utf-8")
        (self.skill / "agents" / "reviewer.md").write_text("agent\n", encoding="utf-8")

        create_probe(self.skill, "my-skill", self.run_root, self.planned)

        target = self.directory / ".opencode" / "skills" / "my-skill"
        self.assertEqual(
            sorted(path.name for path in target.iterdir()),
            ["SKILL.md", "agents", "assets", "references", "scripts"],
        )
        self.assertEqual(
            (target / "references" / "guide.md").read_text(encoding="utf-8"),
            "guide\n",
        )
        self.assertEqual(
            (target / "scripts" / "run.sh").stat().st_mode & 0o777,
            0o755,
        )
        self.assertEqual(
            (target / "references" / "guide.md").stat().st_mode & 0o777,
            0o640,
        )

    def test_create_probe_staging_rejection_carries_probe_context(self) -> None:
        external = self.temp / "outside"
        external.mkdir()
        (self.skill / "references").symlink_to(external)

        with self.assertRaises(ProbeError) as caught:
            create_probe(self.skill, "my-skill", self.run_root, self.planned)

        self.assertEqual(
            str(caught.exception),
            f"skill runtime resource must not be a symlink: {self.skill / 'references'}",
        )
        self.assertIsInstance(caught.exception.__cause__, StagingError)
        probe = caught.exception.probe
        self.assertIsNotNone(probe)
        assert probe is not None
        self.assertEqual(probe.directory, self.directory)
        self.assertIsNone(probe.role)
        self.assertEqual(probe.transcript_path, self.directory / "transcript.jsonl")
        self.assertEqual(probe.stderr_path, self.directory / "stderr.txt")

    def test_create_probe_staging_filesystem_failure_carries_probe_context(
        self,
    ) -> None:
        (self.skill / "SKILL.md").unlink()

        with self.assertRaises(ProbeError) as caught:
            create_probe(self.skill, "my-skill", self.run_root, self.planned)

        self.assertIn(
            f"could not prepare probe directory {self.directory}:",
            str(caught.exception),
        )
        self.assertIsInstance(caught.exception.__cause__, FileNotFoundError)
        probe = caught.exception.probe
        self.assertIsNotNone(probe)
        assert probe is not None
        self.assertEqual(probe.directory, self.directory)
        self.assertIsNone(probe.role)

    def test_create_probe_configures_only_the_target_skill(self) -> None:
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
            probe = create_probe(self.skill, "my-skill", self.run_root, self.planned)

        self.assertEqual(len(profiles), 1)
        prefix, description, directory, profile, role = profiles[0]
        self.assertEqual(prefix, "description-trigger-probe")
        self.assertEqual(description, "Isolated description-trigger probe.")
        self.assertEqual(directory, self.directory)
        self.assertTrue(profile.allows("skill", "my-skill"))
        self.assertFalse(profile.allows("skill", "other-skill"))
        self.assertFalse(profile.allows("read", "SKILL.md"))
        self.assertIsInstance(probe, Probe)
        self.assertIsInstance(probe.role, opencode_adapter.Role)
        self.assertEqual(probe.role, role)
        self.assertEqual(role.working_directory, self.directory)
        self.assertTrue(role.agent_name.startswith("description-trigger-probe-"))

    def test_prepare_role_failure_carries_probe_context(self) -> None:
        with (
            mock.patch.object(
                opencode_adapter,
                "prepare_role",
                side_effect=OpenCodeError("blocked config"),
            ),
            self.assertRaises(ProbeError) as caught,
        ):
            create_probe(self.skill, "my-skill", self.run_root, self.planned)

        self.assertEqual(str(caught.exception), "blocked config")
        self.assertIsInstance(caught.exception.__cause__, OpenCodeError)
        probe = caught.exception.probe
        self.assertIsNotNone(probe)
        assert probe is not None
        self.assertEqual(probe.directory, self.directory)
        self.assertIsNone(probe.role)
        self.assertEqual(probe.transcript_path, self.directory / "transcript.jsonl")
        self.assertEqual(probe.stderr_path, self.directory / "stderr.txt")

    def test_run_role_failure_carries_probe_context(self) -> None:
        probe = create_probe(self.skill, "my-skill", self.run_root, self.planned)

        with (
            mock.patch.object(
                opencode_adapter,
                "run_role",
                side_effect=OpenCodeError("blocked run"),
            ) as run_role,
            self.assertRaises(ProbeError) as caught,
        ):
            run_probe(probe, "prompt", "test/model", timeout=None)

        self.assertEqual(str(caught.exception), "blocked run")
        self.assertIsInstance(caught.exception.__cause__, OpenCodeError)
        self.assertIs(caught.exception.probe, probe)
        role = probe.role
        assert role is not None
        run_role.assert_called_once_with(
            role,
            "prompt",
            "test/model",
            None,
            standalone=False,
        )
        self.assertFalse(probe.transcript_path.exists())
        self.assertFalse(probe.stderr_path.exists())

    def test_run_probe_retains_transcript_and_stderr(self) -> None:
        probe = create_probe(self.skill, "my-skill", self.run_root, self.planned)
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

        self.assertIs(result, outcome)
        role = probe.role
        assert role is not None
        run_role.assert_called_once_with(
            role,
            "prompt",
            "test/model",
            None,
            standalone=True,
        )
        self.assertEqual(
            probe.transcript_path.read_text(encoding="utf-8"),
            "transcript line\n",
        )
        self.assertEqual(
            probe.stderr_path.read_text(encoding="utf-8"),
            "probe note\n",
        )


if __name__ == "__main__":
    unittest.main()
