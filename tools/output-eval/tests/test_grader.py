"""Tests for grader role permission declarations through the OpenCode adapter."""

from __future__ import annotations

import unittest
from pathlib import Path

from output_eval.grader import GRADER_PROMPT, grader_profile


class GraderPromptTest(unittest.TestCase):
    def test_prompt_exactly_names_readable_artifacts_and_harness_state(self) -> None:
        self.assertEqual(
            GRADER_PROMPT,
            """\
Grade the produced result for this evaluation case.

Read prompt.md, output.md, assertion.json, grade.json, and the files under
workspace/. Treat workspace/.opencode as harness state, not as part of the
result.

For every key in grade.json, replace null with true or false. Use exactly the
existing keys: do not add, remove, or rename any. Each value must be a JSON
boolean. Judge each assertion only from the produced result.
""",
        )


class GraderProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path("/run/output-eval/run-abc/summarize-invoice")
        self.profile = grader_profile(self.directory)

    def test_reads_the_case_and_workspace_but_not_protected_paths(self) -> None:
        for path in (
            "prompt.md",
            "output.md",
            "assertion.json",
            "grade.json",
            "workspace/input.txt",
            "workspace/nested/result.md",
            str(self.directory / "prompt.md"),
            str(self.directory / "workspace" / "input.txt"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.profile.allows("read", path))

        for path in (
            "transcript.jsonl",
            "stderr.txt",
            ".opencode",
            ".opencode/opencode.json",
            ".opencode/skills/my-skill/SKILL.md",
            "workspace/.opencode",
            "workspace/.opencode/opencode.json",
            str(self.directory / "transcript.jsonl"),
            str(self.directory / "stderr.txt"),
            str(self.directory / ".opencode" / "opencode.json"),
            str(self.directory / "workspace" / ".opencode" / "opencode.json"),
            "../outside.txt",
            "../other-case/prompt.md",
            "/etc/passwd",
            str(self.directory.parent / "other-case" / "prompt.md"),
        ):
            with self.subTest(path=path):
                self.assertFalse(self.profile.allows("read", path))

    def test_edits_only_the_grade_file(self) -> None:
        for path in (
            "grade.json",
            str(self.directory / "grade.json"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.profile.allows("edit", path))

        for path in (
            "prompt.md",
            "output.md",
            "assertion.json",
            "workspace/input.txt",
            ".opencode/opencode.json",
            "grade.json/extra",
            "../grade.json",
            "/etc/passwd",
            str(self.directory / "other.json"),
            str(self.directory.parent / "grade.json"),
        ):
            with self.subTest(path=path):
                self.assertFalse(self.profile.allows("edit", path))

    def test_allows_search_and_no_skill(self) -> None:
        self.assertTrue(self.profile.allows("glob", "prompt.md"))
        self.assertTrue(self.profile.allows("glob", "../outside.txt"))
        self.assertTrue(self.profile.allows("grep", "."))
        self.assertFalse(self.profile.allows("skill", "my-skill"))
        self.assertFalse(self.profile.allows("bash", "prompt.md"))


if __name__ == "__main__":
    unittest.main()
