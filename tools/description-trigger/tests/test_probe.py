"""Tests for probe preparation through its public interface."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from description_trigger.probe import ProbeError, create_probe, probe_profile
from opencode_adapter import OpenCodeError, PermissionProfile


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
        self.directory = self.temp / "probe"

    def test_create_probe_copies_the_target_skill(self) -> None:
        create_probe(self.skill, "my-skill", self.directory)

        self.assertTrue(
            (
                self.directory / ".opencode" / "skills" / "my-skill" / "SKILL.md"
            ).is_file()
        )
        self.assertTrue((self.directory / ".opencode" / "opencode.json").is_file())

    def test_create_probe_configures_only_the_target_skill(self) -> None:
        profiles = []

        def capture_profile(
            directory: Path,
            agent_name: str,
            description: str,
            profile: PermissionProfile,
        ) -> None:
            profiles.append((directory, agent_name, description, profile))

        with mock.patch(
            "opencode_adapter.write_agent_config", side_effect=capture_profile
        ):
            probe = create_probe(self.skill, "my-skill", self.directory)

        self.assertEqual(len(profiles), 1)
        directory, agent_name, description, profile = profiles[0]
        self.assertEqual(directory, self.directory)
        self.assertEqual(agent_name, probe.agent_name)
        self.assertEqual(description, "Isolated description-trigger probe.")
        self.assertTrue(profile.allows("skill", "my-skill"))
        self.assertFalse(profile.allows("skill", "other-skill"))
        self.assertFalse(profile.allows("read", "SKILL.md"))

    def test_adapter_config_failure_carries_probe_context(self) -> None:
        with (
            mock.patch(
                "opencode_adapter.write_agent_config",
                side_effect=OpenCodeError("blocked config"),
            ),
            self.assertRaises(ProbeError) as caught,
        ):
            create_probe(self.skill, "my-skill", self.directory)

        self.assertEqual(str(caught.exception), "blocked config")
        self.assertIsInstance(caught.exception.__cause__, OpenCodeError)
        probe = caught.exception.probe
        self.assertIsNotNone(probe)
        assert probe is not None
        self.assertEqual(probe.directory, self.directory)
        self.assertTrue(probe.agent_name.startswith("description-trigger-probe-"))
        self.assertEqual(probe.transcript_path, self.directory / "transcript.jsonl")
        self.assertEqual(probe.stderr_path, self.directory / "stderr.txt")


if __name__ == "__main__":
    unittest.main()
