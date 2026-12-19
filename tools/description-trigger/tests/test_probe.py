"""Tests for probe preparation through its public interface."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from description_trigger.probe import ProbeError, create_probe
from opencode_adapter import OpenCodeError


class ProbePreparationTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.skill = self.temp / "my-skill"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("# My Skill\n", encoding="utf-8")
        self.directory = self.temp / "probe"

    def test_config_uses_the_two_rule_probe_profile(self) -> None:
        probe = create_probe(self.skill, "my-skill", self.directory)

        config = json.loads(
            (self.directory / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            config,
            {
                "$schema": "https://opencode.ai/config.json",
                "agents": {
                    probe.agent_name: {
                        "description": "Isolated description-trigger probe.",
                        "mode": "primary",
                        "permissions": [
                            {"action": "*", "resource": "*", "effect": "deny"},
                            {
                                "action": "skill",
                                "resource": "my-skill",
                                "effect": "allow",
                            },
                        ],
                    }
                },
            },
        )
        self.assertTrue(
            (
                self.directory / ".opencode" / "skills" / "my-skill" / "SKILL.md"
            ).is_file()
        )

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
