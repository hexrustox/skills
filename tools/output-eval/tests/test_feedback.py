"""Tests for feedback role permission declarations through the OpenCode adapter."""

from __future__ import annotations

import unittest
from pathlib import Path

from output_eval.feedback import feedback_profile


class FeedbackProfileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.run_root = Path("/run/output-eval/run-abc")
        self.profile = feedback_profile(self.run_root)

    def test_reads_the_whole_run_but_not_outside_paths(self) -> None:
        for path in (
            "prompt.md",
            "summarize-invoice/output.md",
            "summarize-invoice/grade.json",
            ".harness/skill/my-skill/SKILL.md",
            ".harness/skill/my-skill/SPEC.md",
            "feedback.md",
            str(self.run_root / "summarize-invoice" / "output.md"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.profile.allows("read", path))

        for path in (
            "../outside.txt",
            "../other/feedback.md",
            "/etc/passwd",
            str(self.run_root.parent / "outside.txt"),
        ):
            with self.subTest(path=path):
                self.assertFalse(self.profile.allows("read", path))

    def test_edits_only_the_advisory_file(self) -> None:
        for path in (
            "feedback.md",
            str(self.run_root / "feedback.md"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.profile.allows("edit", path))

        for path in (
            "prompt.md",
            "summarize-invoice/output.md",
            "summarize-invoice/grade.json",
            ".opencode/opencode.json",
            ".harness/skill/my-skill/SKILL.md",
            "feedback.md/extra",
            "../feedback.md",
            "/etc/passwd",
            str(self.run_root / "feedback.txt"),
            str(self.run_root.parent / "feedback.md"),
        ):
            with self.subTest(path=path):
                self.assertFalse(self.profile.allows("edit", path))

    def test_allows_search_and_no_skill(self) -> None:
        self.assertTrue(self.profile.allows("glob", "summarize-invoice/output.md"))
        self.assertTrue(self.profile.allows("glob", "../outside.txt"))
        self.assertTrue(self.profile.allows("grep", "."))
        self.assertFalse(self.profile.allows("skill", "my-skill"))
        self.assertFalse(self.profile.allows("bash", "prompt.md"))


if __name__ == "__main__":
    unittest.main()
