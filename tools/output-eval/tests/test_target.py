"""Tests for target role permission declarations through the OpenCode adapter."""

from __future__ import annotations

import unittest
from pathlib import Path

from output_eval.target import target_profile


class TargetProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path("/run/case/workspace")
        self.profile = target_profile(self.workspace, "my-skill")

    def test_reads_the_workspace_but_not_outside_paths(self) -> None:
        for path in (
            "input.txt",
            "nested/input.txt",
            ".opencode/opencode.json",
            ".opencode/skills/my-skill/SKILL.md",
            "AGENTS.md",
            str(self.workspace / "input.txt"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.profile.allows("read", path))

        for path in (
            "../outside.txt",
            "../other/input.txt",
            "/etc/passwd",
            str(self.workspace.parent / "outside.txt"),
        ):
            with self.subTest(path=path):
                self.assertFalse(self.profile.allows("read", path))

    def test_edits_workspace_files_except_protected_harness_paths(self) -> None:
        for path in (
            "input.txt",
            "nested/result.md",
            str(self.workspace / "result.md"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.profile.allows("edit", path))

        for path in (
            ".opencode",
            ".opencode/opencode.json",
            ".opencode/skills/my-skill/SKILL.md",
            "AGENTS.md",
            "CLAUDE.md",
            "opencode.json",
            "opencode.jsonc",
            str(self.workspace / ".opencode" / "opencode.json"),
            str(self.workspace / "AGENTS.md"),
            "../outside.txt",
            "/etc/passwd",
            str(self.workspace.parent / "outside.txt"),
        ):
            with self.subTest(path=path):
                self.assertFalse(self.profile.allows("edit", path))

    def test_allows_search_and_only_the_target_skill(self) -> None:
        self.assertTrue(self.profile.allows("glob", "input.txt"))
        self.assertTrue(self.profile.allows("glob", "../outside.txt"))
        self.assertTrue(self.profile.allows("grep", "."))
        self.assertTrue(self.profile.allows("skill", "my-skill"))
        self.assertFalse(self.profile.allows("skill", "other-skill"))
        self.assertFalse(self.profile.allows("bash", "input.txt"))


if __name__ == "__main__":
    unittest.main()
