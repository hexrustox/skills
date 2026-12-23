"""Tests for target role permission declarations through the OpenCode adapter."""

from __future__ import annotations

import json
import stat
import tempfile
import unittest
from pathlib import Path

import opencode_adapter
from output_eval.errors import EvaluationError
from output_eval.layout import RunLayout
from output_eval.suite import load_suite
from output_eval.target import prepare_case, target_profile
from skill_repeats import plan_repeats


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
            "../original",
            "../original/input.txt",
            "/etc/passwd",
            str(self.workspace.parent / "outside.txt"),
            str(self.workspace.parent / "original"),
            str(self.workspace.parent / "original" / "input.txt"),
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
            "../original",
            "../original/input.txt",
            "/etc/passwd",
            str(self.workspace.parent / "outside.txt"),
            str(self.workspace.parent / "original"),
            str(self.workspace.parent / "original" / "input.txt"),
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

    def test_denies_subagents_other_than_the_target_role(self) -> None:
        self.assertFalse(self.profile.allows("subagent", "general"))
        self.assertFalse(self.profile.allows("subagent", "explore"))
        self.assertFalse(self.profile.allows("subagent", "other-skill"))


class TargetPreparationTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.skill = self.temp / "my-skill"
        case = self.skill / "tests" / "summarize-invoice"
        case.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text(
            "---\nname: my-skill\ndescription: Summarize invoices.\n---\n",
            encoding="utf-8",
        )
        (self.skill / "SPEC.md").write_text("# my-skill\n", encoding="utf-8")
        (case / "eval.json").write_text(
            json.dumps({"prompt": "Summarize the invoice.", "files": {}}),
            encoding="utf-8",
        )
        (case / "assertion.json").write_text(
            json.dumps({"output-states-total": "The output states the total."}),
            encoding="utf-8",
        )
        self.case = case
        self.run_root = self.temp / "run-abc"
        self.run_root.mkdir()
        self.layout = RunLayout(self.run_root, "my-skill").case(
            plan_repeats(["summarize-invoice"]).entries[0]
        )

    def test_prepare_case_returns_a_prepared_target_role(self) -> None:
        suite = load_suite(self.skill)

        role = prepare_case(suite, suite.cases[0], self.layout)

        self.assertIsInstance(role, opencode_adapter.Role)
        self.assertTrue(role.agent_name.startswith("output-eval-target-"))
        self.assertEqual(role.working_directory, self.layout.workspace)
        config = json.loads(
            (self.layout.workspace / ".opencode" / "opencode.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(set(config["agents"]), {role.agent_name})
        self.assertIn(
            {
                "action": "subagent",
                "resource": role.agent_name,
                "effect": "allow",
            },
            config["agents"][role.agent_name]["permissions"],
        )
        self.assertTrue(self.layout.original_workspace.is_dir())
        self.assertEqual(list(self.layout.original_workspace.iterdir()), [])

    def test_prepare_case_populates_the_original_workspace_from_fixture_sources(
        self,
    ) -> None:
        fixtures = self.case / "files"
        source = fixtures / "input" / "invoice.txt"
        source.parent.mkdir(parents=True)
        source.write_text("Total: 42\n", encoding="utf-8")
        source.chmod(0o640)
        (self.case / "eval.json").write_text(
            json.dumps(
                {
                    "prompt": "Summarize the invoice.",
                    "files": {"input/invoice.txt": "docs/nested/invoice.txt"},
                }
            ),
            encoding="utf-8",
        )
        suite = load_suite(self.skill)

        prepare_case(suite, suite.cases[0], self.layout)

        original = self.layout.original_workspace
        self.assertEqual(
            sorted(
                path.relative_to(original).as_posix()
                for path in original.rglob("*")
                if path.is_file()
            ),
            ["docs/nested/invoice.txt"],
        )
        destination = original / "docs" / "nested" / "invoice.txt"
        self.assertEqual(destination.read_text(encoding="utf-8"), "Total: 42\n")
        self.assertEqual(
            stat.S_IMODE(destination.stat().st_mode),
            0o640,
        )
        self.assertEqual(
            stat.S_IMODE(source.stat().st_mode),
            0o640,
        )
        self.assertEqual(source.read_text(encoding="utf-8"), "Total: 42\n")
        self.assertFalse((original / ".opencode").exists())

    def test_prepare_case_wraps_target_filesystem_failure(self) -> None:
        suite = load_suite(self.skill)
        (self.case / "assertion.json").unlink()

        with self.assertRaises(EvaluationError) as caught:
            prepare_case(suite, suite.cases[0], self.layout)

        self.assertIsInstance(caught.exception.__cause__, FileNotFoundError)


if __name__ == "__main__":
    unittest.main()
