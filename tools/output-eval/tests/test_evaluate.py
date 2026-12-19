"""Tests for the evaluate command, driven through the CLI."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import opencode_adapter
from support import (
    DEFAULT_FEEDBACK_TEXT,
    install_fake_opencode,
    max_concurrency,
    run_cli,
    skill_call_stdout,
    text_stdout,
)

JsonPayload = str | dict[str, Any] | list[Any]

TEST_TIMEOUT = 0.2
TEST_GRACE_SECONDS = 0.1


class EvaluateTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.repo = self.temp / "repo"
        self.skill = self.repo / "src" / "my-skill"
        (self.skill / "tests").mkdir(parents=True)
        (self.skill / "SKILL.md").write_text(
            "---\nname: my-skill\ndescription: Summarize invoices.\n---\n",
            encoding="utf-8",
        )
        (self.skill / "SPEC.md").write_text(
            "# my-skill\n\nSummarize invoices.\n", encoding="utf-8"
        )
        self.tmp = self.temp / "tmp"
        self.tmp.mkdir()
        self.marker = self.temp / "opencode-was-launched"
        self.fake_responses_path = self.temp / "fake-opencode-responses.json"
        self.capture = self.temp / "capture"
        self.env = install_fake_opencode(self.temp)
        self.env["SKILL_EVALUATION_RUN_ROOT"] = str(self.tmp)
        self.env["FAKE_OPENCODE_MARKER"] = str(self.marker)
        self.env["FAKE_OPENCODE_SPEC"] = str(self.fake_responses_path)
        self.env["FAKE_OPENCODE_CAPTURE_DIR"] = str(self.capture)
        self.env["FAKE_OPENCODE_TIMELINE"] = str(self.temp / "timeline.jsonl")
        self.write_fake_responses()

    def write_case(
        self,
        identifier: str = "summarize-invoice",
        *,
        prompt: str = "Summarize the invoice in input.txt.",
        files: JsonPayload | None = None,
        assertions: JsonPayload | None = None,
        root: Path | None = None,
    ) -> Path:
        case = (root or self.skill / "tests") / identifier
        case.mkdir(parents=True)
        if files is None:
            files = {}
        if assertions is None:
            assertions = {"output-states-total": "The output states the invoice total."}
        (case / "eval.json").write_text(
            json.dumps({"prompt": prompt, "files": files}),
            encoding="utf-8",
        )
        (case / "assertion.json").write_text(
            json.dumps(assertions),
            encoding="utf-8",
        )
        return case

    def write_cases(self, *identifiers: str) -> None:
        for identifier in identifiers:
            self.write_case(identifier, prompt=f"Summarize {identifier}.")

    def write_fixture(
        self, case: Path, source: str, content: str = "fixture\n"
    ) -> Path:
        path = case / "files" / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_fake_responses(
        self,
        responses: dict[str, dict[str, Any]] | None = None,
        default: dict[str, Any] | None = None,
        graders: dict[str, dict[str, Any]] | None = None,
        default_grader: dict[str, Any] | None = None,
        feedback: dict[str, Any] | None = None,
        default_feedback: dict[str, Any] | None = None,
    ) -> Path:
        document: dict[str, Any] = {
            "cases": responses or {},
            "default": default or {},
            "graders": graders or {},
            "default_grader": default_grader or {},
            "default_feedback": (
                default_feedback
                if default_feedback is not None
                else {"feedback_text": DEFAULT_FEEDBACK_TEXT}
            ),
        }
        if feedback is not None:
            document["feedback"] = feedback
        self.fake_responses_path.write_text(
            json.dumps(document),
            encoding="utf-8",
        )
        return self.fake_responses_path

    def loaded_response(self, output: str = "Done.\n") -> dict[str, Any]:
        return {
            "stdout": text_stdout(output) + skill_call_stdout("my-skill"),
            "exit": 0,
        }

    def run_cli(
        self,
        *arguments: str | Path,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return run_cli(
            *arguments,
            cwd=self.temp,
            env=env or self.env,
            timeout=timeout,
        )

    def evaluate(
        self,
        *arguments: str | Path,
        timeout: float | None = None,
        keep: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """Run evaluate, keeping artifacts by default for inspection."""
        options = (
            (self.skill, "--model", "test/model", "--keep", *arguments)
            if keep
            else (self.skill, "--model", "test/model", *arguments)
        )
        return self.run_cli("evaluate", *options, timeout=timeout)

    def run_directories(self) -> list[Path]:
        return sorted(path for path in self.tmp.iterdir() if path.is_dir())

    def case_directories(self) -> list[Path]:
        return sorted(
            case
            for run in self.run_directories()
            for case in run.iterdir()
            if case.is_dir() and not case.name.startswith(".")
        )

    def case_directory(self, identifier: str = "summarize-invoice") -> Path:
        case = self.run_directories()[0] / identifier
        self.assertTrue(case.is_dir(), f"missing case directory {case}")
        return case

    def workspace(self, identifier: str = "summarize-invoice") -> Path:
        return self.case_directory(identifier) / "workspace"

    def workspace_files(self, identifier: str = "summarize-invoice") -> list[str]:
        workspace = self.workspace(identifier)
        return sorted(
            path.relative_to(workspace).as_posix()
            for path in workspace.rglob("*")
            if path.is_file()
        )

    def invocation(self, identifier: str = "summarize-invoice") -> dict[str, Any]:
        return json.loads(
            (self.capture / f"{identifier}.json").read_text(encoding="utf-8")
        )

    def stdin(self, identifier: str = "summarize-invoice") -> str:
        return (self.capture / f"{identifier}.stdin.txt").read_text(encoding="utf-8")

    def calls(self) -> list[dict[str, Any]]:
        path = self.capture / "calls.jsonl"
        if not path.is_file():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def calls_for(self, role: str) -> list[dict[str, Any]]:
        return [call for call in self.calls() if call["role"] == role]

    def timeline(self) -> list[dict[str, Any]]:
        path = self.temp / "timeline.jsonl"
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def grader_invocation(
        self, identifier: str = "summarize-invoice"
    ) -> dict[str, Any]:
        return json.loads(
            (self.capture / f"{identifier}.grader.json").read_text(encoding="utf-8")
        )

    def grader_stdin(self, identifier: str = "summarize-invoice") -> str:
        return (self.capture / f"{identifier}.grader.stdin.txt").read_text(
            encoding="utf-8"
        )

    def grade_template(self, identifier: str = "summarize-invoice") -> dict[str, Any]:
        return json.loads(
            (self.capture / f"{identifier}.grade-template.json").read_text(
                encoding="utf-8"
            )
        )

    def feedback_invocation(self) -> dict[str, Any]:
        return json.loads((self.capture / "feedback.json").read_text(encoding="utf-8"))

    def feedback_stdin(self) -> str:
        return (self.capture / "feedback.stdin.txt").read_text(encoding="utf-8")


class EvaluateInvocationTest(EvaluateTestCase):
    def test_evaluate_help_documents_the_skill_directory_and_model(self) -> None:
        result = self.run_cli("evaluate", "--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        help_text = " ".join(result.stdout.split())
        self.assertIn("usage: output-eval evaluate", help_text)
        self.assertIn("skill-dir", help_text)
        self.assertIn("--model", help_text)
        self.assertIn("--grader-model", help_text)
        self.assertIn("--feedback-model", help_text)
        self.assertIn("--timeout", help_text)
        self.assertIn(
            "Timeout for each OpenCode run in seconds (default: None).", help_text
        )
        self.assertIn("--jobs", help_text)
        self.assertIn("Maximum cases to run concurrently (default: 1)", help_text)
        self.assertIn("--parallel", help_text)
        self.assertIn("--standalone", help_text)
        self.assertIn("--keep", help_text)
        self.assertIn("--cases", help_text)
        self.assertNotIn("--repeats", help_text)

    def test_nonpositive_timeout_exits_2_without_launching_opencode(self) -> None:
        self.write_case()

        result = self.evaluate("--timeout", "0")

        self.assertEqual(result.returncode, 2)
        self.assertIn("positive number of seconds", result.stderr)
        self.assertFalse(self.marker.exists(), "invalid timeout launched OpenCode")

    def test_invalid_jobs_exits_2_without_launching_opencode(self) -> None:
        self.write_case()

        for value in ("0", "-1", "two"):
            with self.subTest(value=value):
                result = self.evaluate("--jobs", value)

                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("jobs", result.stderr)
                self.assertFalse(self.marker.exists(), "invalid jobs launched OpenCode")

    def test_parallel_conflicts_with_jobs_before_launching_opencode(self) -> None:
        self.write_case()

        result = self.evaluate("--parallel", "--jobs", "2")

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("--parallel", result.stderr)
        self.assertIn("--jobs", result.stderr)
        self.assertIn("not allowed with argument", result.stderr)
        self.assertFalse(self.marker.exists(), "conflicting flags launched OpenCode")

    def test_model_is_required(self) -> None:
        result = self.run_cli("evaluate", self.skill)

        self.assertEqual(result.returncode, 2)
        self.assertIn("--model", result.stderr)
        self.assertFalse(self.marker.exists(), "missing model launched OpenCode")

    def test_invalid_case_exits_2_without_launching_opencode(self) -> None:
        case = self.write_case()
        (case / "eval.json").write_text("{ not json", encoding="utf-8")

        result = self.evaluate()

        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid JSON", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.run_directories(), [])

    def test_no_cases_exits_2_without_launching_opencode(self) -> None:
        result = self.evaluate()

        self.assertEqual(result.returncode, 2)
        self.assertIn("no eval cases", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.run_directories(), [])

    def test_missing_skill_manifest_exits_2_without_launching_opencode(self) -> None:
        (self.skill / "SKILL.md").unlink()

        result = self.evaluate()

        self.assertEqual(result.returncode, 2)
        self.assertIn("SKILL.md", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.run_directories(), [])

    def test_missing_spec_does_not_block_evaluation(self) -> None:
        self.write_case()
        (self.skill / "SPEC.md").unlink()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)

    def test_explicit_cases_directory_is_used(self) -> None:
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate("--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertTrue(self.case_directory().is_dir())

    def test_explicit_cases_directory_ignores_the_skill_tests(self) -> None:
        (self.skill / "tests" / "broken").mkdir()
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate("--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)

    def test_skill_without_tests_directory_evaluates_with_cases_option(self) -> None:
        (self.skill / "tests").rmdir()
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate("--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)

    def test_missing_cases_directory_exits_2_without_launching_opencode(self) -> None:
        cases = self.temp / "missing-cases"

        result = self.evaluate("--cases", cases)

        self.assertEqual(result.returncode, 2)
        self.assertIn("no eval cases", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.run_directories(), [])

    def test_unusable_run_root_exits_2_without_launching_opencode(self) -> None:
        self.write_case()
        root_file = self.temp / "run-root"
        root_file.write_text("not a directory", encoding="utf-8")
        env = {**self.env, "SKILL_EVALUATION_RUN_ROOT": str(root_file)}

        result = self.run_cli("evaluate", self.skill, "--model", "test/model", env=env)

        self.assertEqual(result.returncode, 2)
        self.assertIn("could not create a run directory", result.stderr)
        self.assertFalse(self.marker.exists(), "invalid run root launched OpenCode")


class EvaluateLayoutTest(EvaluateTestCase):
    def test_case_directory_holds_config_prompt_assertions_workspace_and_results(
        self,
    ) -> None:
        case = self.write_case(files={"invoice.txt": "input/invoice.txt"})
        self.write_fixture(case, "invoice.txt", "Total: 42\n")
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertRegex(run_directories[0].name, r"^run-[a-z0-9_]+$")
        self.assertIn(f"Run root: {run_directories[0]}", result.stdout)

        directory = self.case_directory()
        self.assertFalse((directory / "eval.json").exists())
        self.assertTrue((directory / "assertion.json").is_file())
        self.assertTrue((directory / "prompt.md").is_file())
        self.assertTrue((directory / "output.md").is_file())
        self.assertTrue((directory / "transcript.jsonl").is_file())
        self.assertTrue((directory / "stderr.txt").is_file())
        self.assertTrue(
            (directory / "workspace" / ".opencode" / "opencode.json").is_file()
        )
        self.assertTrue(
            (
                directory
                / "workspace"
                / ".opencode"
                / "skills"
                / "my-skill"
                / "SKILL.md"
            ).is_file()
        )
        self.assertEqual(
            (directory / "assertion.json").read_text(encoding="utf-8"),
            (case / "assertion.json").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            (directory / "prompt.md").read_text(encoding="utf-8"),
            "Summarize the invoice in input.txt.",
        )
        self.assertEqual(
            (directory / "output.md").read_text(encoding="utf-8"), "Done.\n"
        )
        self.assertEqual(
            (directory / "transcript.jsonl").read_text(encoding="utf-8"),
            self.loaded_response()["stdout"],
        )
        self.assertEqual((directory / "stderr.txt").read_text(encoding="utf-8"), "")

    def test_only_mapped_fixtures_and_runtime_skill_resources_reach_the_workspace(
        self,
    ) -> None:
        case = self.write_case(
            files={
                "input/invoice.txt": "input/invoice.txt",
                "notes.md": "docs/notes.md",
            }
        )
        invoice = self.write_fixture(case, "input/invoice.txt", "Total: 42\n")
        notes = self.write_fixture(case, "notes.md", "Notes\n")
        self.write_fixture(case, "unused.txt", "unused\n")
        invoice.chmod(0o640)
        notes.chmod(0o600)

        skill = self.skill
        (skill / "SPEC.md").write_text("contract\n", encoding="utf-8")
        (skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
        (skill / "description-trigger.json").write_text("{}", encoding="utf-8")
        (skill / "notes.txt").write_text("loose\n", encoding="utf-8")
        (skill / ".hidden").write_text("hidden\n", encoding="utf-8")
        for name in ("references", "scripts", "assets", "agents"):
            (skill / name).mkdir()
        (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        script = skill / "scripts" / "run.sh"
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        script.chmod(0o755)
        (skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
        (skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.workspace_files(),
            [
                ".opencode/opencode.json",
                ".opencode/skills/my-skill/SKILL.md",
                ".opencode/skills/my-skill/agents/helper.md",
                ".opencode/skills/my-skill/assets/logo.txt",
                ".opencode/skills/my-skill/references/guide.md",
                ".opencode/skills/my-skill/scripts/run.sh",
                "docs/notes.md",
                "input/invoice.txt",
            ],
        )
        workspace = self.workspace()
        self.assertEqual(
            stat.S_IMODE((workspace / "input" / "invoice.txt").stat().st_mode),
            0o640,
        )
        self.assertEqual(
            stat.S_IMODE((workspace / "docs" / "notes.md").stat().st_mode),
            0o600,
        )
        self.assertEqual(
            stat.S_IMODE(
                (workspace / ".opencode" / "skills" / "my-skill" / "scripts" / "run.sh")
                .stat()
                .st_mode
            ),
            0o755,
        )

    def test_symlinked_runtime_resource_is_rejected(self) -> None:
        self.write_case()
        (self.skill / "tests" / "secret.md").write_text("secret\n", encoding="utf-8")
        (self.skill / "references").mkdir()
        os.symlink(
            self.skill / "tests" / "secret.md",
            self.skill / "references" / "leak.md",
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("symlink", result.stdout)
        self.assertFalse(self.marker.exists(), "rejected skill launched OpenCode")
        workspace = self.workspace()
        self.assertFalse(
            (workspace / ".opencode" / "skills" / "my-skill" / "references").exists()
        )

    def test_symlinked_skill_manifest_is_rejected(self) -> None:
        self.write_case()
        manifest = self.skill / "SKILL.md"
        real = self.skill / "manifest.md"
        manifest.rename(real)
        os.symlink(real, manifest)

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("symlink", result.stdout)
        self.assertFalse(self.marker.exists(), "rejected skill launched OpenCode")

    def test_each_case_gets_a_fresh_workspace_and_target_agent(self) -> None:
        first = self.write_case(files={"input.txt": "input.txt"})
        self.write_fixture(first, "input.txt", "first\n")
        second = self.write_case(
            "second-case",
            prompt="Summarize the second invoice.",
            files={"input.txt": "input.txt"},
        )
        self.write_fixture(second, "input.txt", "second\n")
        self.write_fake_responses(
            responses={
                "summarize-invoice": self.loaded_response(),
                "second-case": self.loaded_response(),
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.case_directories()), 2)
        self.assertEqual(len(self.run_directories()), 1)
        self.assertEqual(
            (self.workspace() / "input.txt").read_text(encoding="utf-8"), "first\n"
        )
        self.assertEqual(
            (self.workspace("second-case") / "input.txt").read_text(encoding="utf-8"),
            "second\n",
        )
        first_config = json.loads(
            (self.workspace() / ".opencode" / "opencode.json").read_text(
                encoding="utf-8"
            )
        )
        second_config = json.loads(
            (self.workspace("second-case") / ".opencode" / "opencode.json").read_text(
                encoding="utf-8"
            )
        )
        first_agent = next(iter(first_config["agents"]))
        second_agent = next(iter(second_config["agents"]))
        self.assertNotEqual(first_agent, second_agent)

    def test_target_config_allows_file_tools_and_only_the_target_skill(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        workspace = self.workspace()
        config = json.loads(
            (workspace / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(config["agents"]), 1)
        agent_name, definition = next(iter(config["agents"].items()))
        self.assertEqual(definition["mode"], "primary")
        self.assertNotIn("model", definition)
        self.assertNotIn("prompt", definition)
        self.assertNotIn("steps", definition)

        permissions = definition["permissions"]
        self.assertEqual(
            permissions[0],
            {"action": "*", "resource": "*", "effect": "deny"},
        )
        allows = [
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "allow"
        ]
        self.assertEqual(
            {action for action, _ in allows},
            {"read", "glob", "grep", "edit", "skill"},
        )
        self.assertIn(("skill", "my-skill"), allows)
        self.assertIn(("read", ".opencode/skills/*"), allows)

        denies = {
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "deny"
        }
        for path in (
            ".opencode",
            ".opencode/*",
            "opencode.json",
            "opencode.jsonc",
            "AGENTS.md",
            "CLAUDE.md",
        ):
            with self.subTest(path=path):
                self.assertIn(("edit", path), denies)
        positions = {
            (rule["action"], rule["resource"]): index
            for index, rule in enumerate(permissions)
        }
        for path in (
            ".opencode",
            ".opencode/*",
            "opencode.json",
            "opencode.jsonc",
            "AGENTS.md",
            "CLAUDE.md",
        ):
            with self.subTest(path=path):
                self.assertLess(positions[("edit", "*")], positions[("edit", path)])
                self.assertLess(
                    positions[("edit", f"{workspace}/*")],
                    positions[("edit", f"{workspace}/{path}")],
                )

        invocation = self.invocation()
        self.assertEqual(invocation["arguments"][4], agent_name)

    def test_target_config_write_failure_is_an_evaluation_error(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())
        original = opencode_adapter.write_agent_config

        def write_agent_config(
            directory: Path,
            agent_name: str,
            description: str,
            profile: opencode_adapter.PermissionProfile,
        ) -> None:
            if agent_name.startswith("output-eval-target-"):
                raise opencode_adapter.OpenCodeError("blocked target config")
            original(directory, agent_name, description, profile)

        with mock.patch.object(
            opencode_adapter, "write_agent_config", side_effect=write_agent_config
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: blocked target config", result.stdout)
        self.assertEqual(self.calls_for("target"), [])

    def test_prompt_is_preserved_and_combined_with_the_skill_instruction_on_stdin(
        self,
    ) -> None:
        prompt = 'Summarize "input.txt".\nKeep it short.\n'
        self.write_case(prompt=prompt)
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        directory = self.case_directory()
        self.assertEqual((directory / "prompt.md").read_text(encoding="utf-8"), prompt)
        self.assertEqual(
            self.stdin(),
            "Use the skill tool to load the my-skill skill, then complete this "
            f"request.\n\n{prompt}",
        )

    def test_target_command_uses_the_workspace_and_archived_json_output(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(
            (self.workspace() / ".opencode" / "opencode.json").read_text(
                encoding="utf-8"
            )
        )
        agent_name = next(iter(config["agents"]))
        invocation = self.invocation()
        self.assertEqual(
            invocation["arguments"],
            [
                "run",
                "--format",
                "json",
                "--agent",
                agent_name,
                "--model",
                "test/model",
                "--archived",
            ],
        )
        workspace = str(self.workspace())
        self.assertEqual(invocation["cwd"], workspace)
        self.assertEqual(invocation["pwd"], workspace)

    def test_standalone_is_passed_through_to_opencode(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate("--standalone")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.invocation()["arguments"][-1], "--standalone")
        self.assertEqual(self.grader_invocation()["arguments"][-1], "--standalone")
        self.assertEqual(self.feedback_invocation()["arguments"][-1], "--standalone")

    def test_output_md_contains_the_final_assistant_message(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": (
                    text_stdout("First message.\n", message_id="msg_first")
                    + skill_call_stdout("my-skill")
                    + text_stdout("Final ", message_id="msg_final")
                    + text_stdout("answer.\n", message_id="msg_final")
                    + text_stdout("Not shown.\n", event_type="reasoning")
                ),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.case_directory() / "output.md").read_text(encoding="utf-8"),
            "Final answer.\n",
        )

    def test_text_without_a_message_id_is_not_used_as_output(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": (
                    skill_call_stdout("my-skill")
                    + text_stdout("Final.\n", message_id="msg_final")
                    + text_stdout("Anonymous.\n", message_id="")
                ),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.case_directory() / "output.md").read_text(encoding="utf-8"),
            "Final.\n",
        )


class EvaluateLoadTest(EvaluateTestCase):
    def test_each_target_run_reads_its_transcript_once(self) -> None:
        self.write_cases("first-case", "second-case")
        self.write_fake_responses(default=self.loaded_response())
        original = opencode_adapter.read_transcript
        reads: list[str] = []

        def read_transcript(
            text: str, skill_id: str
        ) -> opencode_adapter.TranscriptFacts:
            reads.append(skill_id)
            return original(text, skill_id)

        with mock.patch.object(
            opencode_adapter, "read_transcript", side_effect=read_transcript
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(self.calls_for("target")), 2)
        self.assertEqual(reads, ["my-skill", "my-skill"])

    def test_completed_target_skill_call_reports_loaded_and_exits_zero(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertIn(f"Run root: {self.run_directories()[0]}", result.stdout)

    def test_missing_target_skill_call_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(default={"stdout": text_stdout("Done.\n"), "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: target skill my-skill was not loaded", result.stdout)
        self.assertNotEqual(self.run_directories(), [])

    def test_errored_target_skill_call_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill", status="error"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: target skill call failed: denied", result.stdout)
        self.assertEqual(self.calls_for("grader"), [])
        self.assertEqual(len(self.calls_for("feedback")), 1)

    def test_incomplete_target_skill_call_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill", status="running"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn(
            "Error: target skill call did not reach a terminal status",
            result.stdout,
        )
        self.assertEqual(self.calls_for("grader"), [])
        self.assertEqual(len(self.calls_for("feedback")), 1)

    def test_errored_target_call_after_a_completed_one_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill")
                + skill_call_stdout("my-skill", status="error"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: target skill call failed: denied", result.stdout)

    def test_other_skill_call_does_not_count_as_the_target_skill(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": skill_call_stdout("another-skill"), "exit": 0}
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Diagnostic: other skill loaded: another-skill", result.stdout)

    def test_skill_id_match_is_exact(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": skill_call_stdout("my-skill-extra"), "exit": 0}
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Diagnostic: other skill loaded: my-skill-extra", result.stdout)

    def test_legacy_name_field_is_recognized(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill", field="name"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)

    def test_run_level_error_after_completed_target_call_still_loads(self) -> None:
        self.write_case()
        error_event = json.dumps(
            {
                "type": "error",
                "timestamp": 1,
                "sessionID": "ses_evaluation",
                "error": {"type": "unknown", "message": "evaluation failed"},
            }
        )
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill") + error_event + "\n",
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertIn("Diagnostic: evaluation failed", result.stdout)

    def test_run_level_error_event_is_error(self) -> None:
        self.write_case()
        error_event = json.dumps(
            {
                "type": "error",
                "timestamp": 1,
                "sessionID": "ses_evaluation",
                "error": {"type": "unknown", "message": "evaluation failed"},
            }
        )
        self.write_fake_responses(default={"stdout": error_event + "\n", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: evaluation failed", result.stdout)

    def test_malformed_transcript_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(default={"stdout": "{ not json\n", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: transcript contained a malformed line", result.stdout)

    def test_nonzero_exit_after_completed_target_call_with_output_is_graded(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": (
                    skill_call_stdout("my-skill") + text_stdout("Late answer.\n")
                ),
                "exit": 1,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertIn(
            "Note: OpenCode exited with 1 after the target skill call",
            result.stdout,
        )

    def test_nonzero_exit_with_a_workspace_change_is_graded_with_a_note(
        self,
    ) -> None:
        self.write_case(files={"input.txt": "input.txt"})
        self.write_fixture(self.skill / "tests" / "summarize-invoice", "input.txt")
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill"),
                "exit": 1,
                "write_files": {"result.txt": "changed\n"},
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertIn(
            "Note: OpenCode exited with 1 after the target skill call",
            result.stdout,
        )
        self.assertEqual(len(self.calls_for("grader")), 1)
        self.assertEqual(
            (self.workspace() / "result.txt").read_text(encoding="utf-8"),
            "changed\n",
        )

    def test_nonzero_exit_without_output_or_changes_is_an_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": skill_call_stdout("my-skill"), "exit": 1}
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice load=LOADED", result.stdout)
        self.assertIn(
            "Error: target exited with 1 after loading my-skill with no output "
            "and no workspace changes",
            result.stdout,
        )
        self.assertEqual(self.calls_for("grader"), [])
        self.assertEqual(len(self.calls_for("feedback")), 1)
        self.assertFalse((self.case_directory() / "grade.json").exists())

    def test_nonzero_exit_with_unassociated_text_only_is_an_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout": skill_call_stdout("my-skill")
                + text_stdout("Ignored.\n", message_id=""),
                "exit": 1,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(
            "Error: target exited with 1 after loading my-skill with no output "
            "and no workspace changes",
            result.stdout,
        )

    def test_error_takes_precedence_over_loaded_in_the_exit_code(self) -> None:
        self.write_case("first-case")
        self.write_case("second-case", prompt="Summarize the second invoice.")
        self.write_fake_responses(
            responses={
                "first-case": self.loaded_response(),
                "second-case": {"stdout": text_stdout("No skill.\n"), "exit": 0},
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("PASS first-case load=LOADED", result.stdout)
        self.assertIn("ERROR second-case", result.stdout)
        self.assertEqual(len(self.case_directories()), 2)
        self.assertEqual(len(self.run_directories()), 1)


class EvaluateTimeoutTest(EvaluateTestCase):
    def setUp(self) -> None:
        super().setUp()
        grace = mock.patch(
            "opencode_adapter._TERMINATION_GRACE_SECONDS",
            TEST_GRACE_SECONDS,
        )
        grace.start()
        self.addCleanup(grace.stop)

    def test_target_timeout_is_error_skips_the_grader_and_still_runs_feedback(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(default={"sleep": 30})

        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn(f"Error: target timed out after {TEST_TIMEOUT}s", result.stdout)
        self.assertEqual(self.calls_for("grader"), [])
        self.assertEqual(len(self.calls_for("feedback")), 1)
        self.assertFalse((self.case_directory() / "grade.json").exists())
        self.assertTrue((self.capture / "summarize-invoice.sigterm.txt").is_file())

    def test_target_timeout_after_a_completed_load_is_still_an_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={
                "stdout_before_sleep": skill_call_stdout("my-skill"),
                "sleep": 30,
            }
        )

        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice load=LOADED", result.stdout)
        self.assertIn(f"Error: target timed out after {TEST_TIMEOUT}s", result.stdout)
        self.assertEqual(self.calls_for("grader"), [])

    def test_ignored_sigterm_is_killed_after_the_grace_period(self) -> None:
        self.write_case()
        self.write_fake_responses(default={"sleep": 30, "ignore_sigterm": True})

        started = time.monotonic()
        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)
        elapsed = time.monotonic() - started

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(f"Error: target timed out after {TEST_TIMEOUT}s", result.stdout)
        self.assertTrue((self.capture / "summarize-invoice.sigterm.txt").is_file())
        self.assertGreaterEqual(elapsed, TEST_TIMEOUT + TEST_GRACE_SECONDS - 0.1)
        self.assertLess(elapsed, 5)

    def test_feedback_receives_the_target_timeout_diagnostic(self) -> None:
        self.write_case()
        self.write_fake_responses(default={"sleep": 30})

        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)

        self.assertEqual(result.returncode, 2, result.stdout)
        prompt = self.feedback_stdin()
        self.assertIn("summarize-invoice: ERROR load=ERROR", prompt)
        self.assertIn(f"target timed out after {TEST_TIMEOUT}s", prompt)

    def test_grader_timeout_is_error_without_a_retry_and_still_runs_feedback(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"sleep": 30},
        )

        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice load=LOADED", result.stdout)
        self.assertIn(f"Error: grader timed out after {TEST_TIMEOUT}s", result.stdout)
        self.assertEqual(len(self.calls_for("grader")), 1)
        self.assertEqual(len(self.calls_for("feedback")), 1)
        self.assertTrue(
            (self.capture / "summarize-invoice.grader.sigterm.txt").is_file()
        )

    def test_grader_ignored_sigterm_is_killed_after_the_grace_period(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"sleep": 30, "ignore_sigterm": True},
        )

        started = time.monotonic()
        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)
        elapsed = time.monotonic() - started

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(f"Error: grader timed out after {TEST_TIMEOUT}s", result.stdout)
        self.assertEqual(len(self.calls_for("grader")), 1)
        self.assertTrue(
            (self.capture / "summarize-invoice.grader.sigterm.txt").is_file()
        )
        self.assertGreaterEqual(elapsed, TEST_TIMEOUT + TEST_GRACE_SECONDS - 0.1)
        self.assertLess(elapsed, 5)

    def test_feedback_timeout_warns_and_keeps_the_case_exit_code(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={
                "sleep": 30,
                "stderr_before_sleep": "feedback still running\n",
            },
        )

        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(
            f"Feedback error: feedback agent timed out after {TEST_TIMEOUT}s",
            result.stdout,
        )
        self.assertIn("feedback still running", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)
        self.assertEqual(len(self.calls_for("feedback")), 1)
        run_root = self.run_directories()[0]
        self.assertTrue(run_root.is_dir())
        self.assertTrue((self.capture / "feedback.sigterm.txt").is_file())

    def test_feedback_ignored_sigterm_is_killed_after_the_grace_period(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={"sleep": 30, "ignore_sigterm": True},
        )

        started = time.monotonic()
        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)
        elapsed = time.monotonic() - started

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(
            f"Feedback error: feedback agent timed out after {TEST_TIMEOUT}s",
            result.stdout,
        )
        self.assertTrue((self.capture / "feedback.sigterm.txt").is_file())
        self.assertGreaterEqual(elapsed, TEST_TIMEOUT + TEST_GRACE_SECONDS - 0.1)
        self.assertLess(elapsed, 5)

    def test_feedback_timeout_does_not_change_a_failure_exit_code(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": False}},
            feedback={"sleep": 30},
        )

        result = self.evaluate("--timeout", str(TEST_TIMEOUT), timeout=10)

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL summarize-invoice", result.stdout)
        self.assertIn(
            f"Feedback error: feedback agent timed out after {TEST_TIMEOUT}s",
            result.stdout,
        )
        self.assertEqual(len(self.calls_for("feedback")), 1)


class EvaluateGradeTest(EvaluateTestCase):
    def assert_grade_error(
        self, result: subprocess.CompletedProcess[str], fragment: str
    ) -> None:
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice load=LOADED", result.stdout)
        self.assertIn(f"Error: {fragment}", result.stdout)

    def test_successful_load_runs_one_grader_with_a_null_grade_template(self) -> None:
        self.write_case(
            assertions={
                "output-states-total": "The output states the invoice total.",
                "output-mentions-currency": "The output mentions a currency.",
            }
        )
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={
                "stdout": text_stdout("Graded.\n"),
                "stderr": "grader noise\n",
            },
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertEqual(len(self.calls_for("grader")), 1)
        self.assertEqual(
            self.grade_template(),
            {"output-states-total": None, "output-mentions-currency": None},
        )

        invocation = self.grader_invocation()
        self.assertEqual(
            invocation["arguments"],
            [
                "run",
                "--format",
                "json",
                "--agent",
                invocation["agent"],
                "--model",
                "test/model",
                "--archived",
            ],
        )
        self.assertEqual(invocation["cwd"], str(self.case_directory()))
        self.assertIn("grade.json", self.grader_stdin())
        self.assertIn("assertion.json", self.grader_stdin())
        self.assertIn("output.md", self.grader_stdin())
        directory = self.case_directory()
        self.assertEqual(
            (directory / "grader-transcript.jsonl").read_text(encoding="utf-8"),
            text_stdout("Graded.\n"),
        )
        self.assertEqual(
            (directory / "grader-stderr.txt").read_text(encoding="utf-8"),
            "grader noise\n",
        )
        self.assertEqual(
            json.loads((directory / "grade.json").read_text(encoding="utf-8")),
            {"output-states-total": True, "output-mentions-currency": True},
        )

    def test_grader_model_defaults_to_model_and_can_be_overridden(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        default = self.evaluate()

        self.assertEqual(default.returncode, 0, default.stdout)
        self.assertEqual(self.grader_invocation()["arguments"][6], "test/model")
        self.assertIn("Grader model: test/model", default.stdout)

        override = self.evaluate("--grader-model", "test/grader")

        self.assertEqual(override.returncode, 0, override.stdout)
        self.assertEqual(self.grader_invocation()["arguments"][6], "test/grader")
        self.assertIn("Model: test/model", override.stdout)
        self.assertIn("Grader model: test/grader", override.stdout)

    def test_each_case_gets_a_fresh_grader_agent(self) -> None:
        self.write_case("first-case")
        self.write_case("second-case", prompt="Second invoice.")
        self.write_fake_responses(
            responses={
                "first-case": self.loaded_response(),
                "second-case": self.loaded_response(),
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        graders = self.calls_for("grader")
        self.assertEqual(len(graders), 2)
        self.assertEqual(len({call["agent"] for call in graders}), 2)

    def test_grader_config_scopes_reads_and_allows_only_the_grade_edit(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        case = self.case_directory()
        config = json.loads(
            (case / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(config["agents"]), 1)
        agent_name, definition = next(iter(config["agents"].items()))
        self.assertTrue(agent_name.startswith("output-eval-grader-"))
        self.assertEqual(definition["mode"], "primary")
        self.assertNotIn("model", definition)
        self.assertNotIn("prompt", definition)
        self.assertNotIn("steps", definition)

        permissions = definition["permissions"]
        self.assertEqual(
            permissions[0],
            {"action": "*", "resource": "*", "effect": "deny"},
        )
        allows = {
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "allow"
        }
        self.assertEqual(
            {action for action, _ in allows},
            {"read", "glob", "grep", "edit"},
        )
        self.assertIn(("read", "*"), allows)
        self.assertIn(("read", f"{case}/*"), allows)
        self.assertIn(("edit", "grade.json"), allows)
        self.assertIn(("edit", f"{case}/grade.json"), allows)

        denies = {
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "deny"
        }
        denied_paths = (
            "transcript.jsonl",
            "stderr.txt",
            "../*",
            ".opencode",
            ".opencode/*",
            "workspace/.opencode",
            "workspace/.opencode/*",
        )
        for path in denied_paths:
            with self.subTest(path=path):
                self.assertIn(("read", path), denies)
                self.assertIn(("read", f"{case}/{path}"), denies)
        self.assertNotIn(("skill", "my-skill"), allows)

        positions = {
            (rule["action"], rule["resource"]): index
            for index, rule in enumerate(permissions)
        }
        run_root = case.parent
        self.assertLess(positions[("read", "*")], positions[("read", f"{run_root}/*")])
        self.assertLess(
            positions[("read", f"{run_root}/*")],
            positions[("read", f"{case}/*")],
        )
        for path in denied_paths:
            with self.subTest(path=path):
                self.assertLess(positions[("read", "*")], positions[("read", path)])
                self.assertLess(
                    positions[("read", f"{case}/*")],
                    positions[("read", f"{case}/{path}")],
                )
        self.assertLess(positions[("edit", "*")], positions[("edit", "grade.json")])
        self.assertLess(
            positions[("edit", "*")], positions[("edit", f"{case}/grade.json")]
        )

    def test_grader_config_write_failure_is_an_evaluation_error(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())
        original = opencode_adapter.write_agent_config

        def write_agent_config(
            directory: Path,
            agent_name: str,
            description: str,
            profile: opencode_adapter.PermissionProfile,
        ) -> None:
            if agent_name.startswith("output-eval-grader-"):
                raise opencode_adapter.OpenCodeError("blocked grader config")
            original(directory, agent_name, description, profile)

        with mock.patch.object(
            opencode_adapter, "write_agent_config", side_effect=write_agent_config
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Error: blocked grader config", result.stdout)
        self.assertEqual(self.calls_for("grader"), [])

    def test_all_true_assertions_pass_and_exit_zero(self) -> None:
        self.write_case(
            assertions={
                "output-states-total": "The output states the invoice total.",
                "output-mentions-currency": "The output mentions a currency.",
            }
        )
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={
                "grade": {
                    "output-states-total": True,
                    "output-mentions-currency": True,
                }
            },
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("PASS summarize-invoice load=LOADED", result.stdout)
        self.assertIn("Assertion output-states-total: true", result.stdout)
        self.assertIn("Assertion output-mentions-currency: true", result.stdout)

    def test_any_false_assertion_fails_and_exits_one(self) -> None:
        self.write_case(
            assertions={
                "output-states-total": "The output states the invoice total.",
                "output-mentions-currency": "The output mentions a currency.",
            }
        )
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={
                "grade": {
                    "output-states-total": True,
                    "output-mentions-currency": False,
                }
            },
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL summarize-invoice load=LOADED", result.stdout)
        self.assertIn("Assertion output-states-total: true", result.stdout)
        self.assertIn("Assertion output-mentions-currency: false", result.stdout)

    def test_null_grade_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": None}},
        )

        result = self.evaluate()

        self.assert_grade_error(
            result, "grade.json assertion 'output-states-total' must be a boolean"
        )
        self.assertIn("Assertion output-states-total: ERROR", result.stdout)

    def test_missing_grade_assertion_is_error(self) -> None:
        self.write_case(
            assertions={
                "output-states-total": "The output states the invoice total.",
                "output-mentions-currency": "The output mentions a currency.",
            }
        )
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": True}},
        )

        result = self.evaluate()

        self.assert_grade_error(
            result,
            "grade.json is missing assertion(s): output-mentions-currency",
        )

    def test_extra_grade_assertion_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={
                "grade": {"output-states-total": True, "invented-claim": True}
            },
        )

        result = self.evaluate()

        self.assert_grade_error(
            result, "grade.json has unknown assertion(s): invented-claim"
        )

    def test_non_boolean_grade_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": 1}},
        )

        result = self.evaluate()

        self.assert_grade_error(
            result, "grade.json assertion 'output-states-total' must be a boolean"
        )

    def test_malformed_grade_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade_text": "{ not json"},
        )

        result = self.evaluate()

        self.assert_grade_error(result, "grade.json is not valid JSON")

    def test_missing_grade_file_is_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"delete_grade": True},
        )

        result = self.evaluate()

        self.assert_grade_error(result, "grade.json is missing")

    def test_invalid_grade_is_not_retried(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": None}},
        )

        result = self.evaluate()

        self.assert_grade_error(
            result, "grade.json assertion 'output-states-total' must be a boolean"
        )
        self.assertEqual(len(self.calls_for("grader")), 1)

    def test_target_load_error_skips_the_grader(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": text_stdout("No skill.\n"), "exit": 0}
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertEqual(self.calls_for("grader"), [])
        self.assertFalse((self.case_directory() / "grade.json").exists())

    def test_error_outranks_failure_in_the_exit_code(self) -> None:
        self.write_case("first-case")
        self.write_case("second-case", prompt="Second invoice.")
        self.write_fake_responses(
            responses={
                "first-case": self.loaded_response(),
                "second-case": self.loaded_response(),
            },
            graders={
                "first-case": {"grade": {"output-states-total": False}},
                "second-case": {"grade": {"output-states-total": None}},
            },
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("FAIL first-case load=LOADED", result.stdout)
        self.assertIn("ERROR second-case load=LOADED", result.stdout)

    def test_report_lists_assertions_load_duration_models_version_and_run_root(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertRegex(
            result.stdout,
            r"PASS summarize-invoice load=LOADED duration=\d+\.\d+s",
        )
        self.assertIn("Assertion output-states-total: true", result.stdout)
        self.assertIn("Model: test/model", result.stdout)
        self.assertIn("Grader model: test/model", result.stdout)
        self.assertIn("Feedback model: test/model", result.stdout)
        self.assertIn("OpenCode version: fake-opencode 9.9.9", result.stdout)
        self.assertRegex(result.stdout, r"Total duration: \d+\.\d+s")
        self.assertIn(f"Run root: {self.run_directories()[0]}", result.stdout)


class EvaluateFeedbackTest(EvaluateTestCase):
    def test_one_feedback_agent_runs_after_all_cases(self) -> None:
        self.write_case("first-case")
        self.write_case("second-case", prompt="Second invoice.")
        self.write_fake_responses(
            responses={
                "first-case": self.loaded_response(),
                "second-case": self.loaded_response(),
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        feedback_calls = self.calls_for("feedback")
        self.assertEqual(len(feedback_calls), 1)
        self.assertEqual(feedback_calls[0]["cwd"], str(self.run_directories()[0]))
        self.assertEqual(self.calls()[-1]["role"], "feedback")
        self.assertEqual(len(self.calls_for("target")), 2)
        self.assertEqual(len(self.calls_for("grader")), 2)

    def test_feedback_config_scopes_reads_and_allows_only_the_feedback_edit(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        run_root = self.run_directories()[0]
        config = json.loads(
            (run_root / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(config["agents"]), 1)
        agent_name, definition = next(iter(config["agents"].items()))
        self.assertTrue(agent_name.startswith("output-eval-feedback-"))
        self.assertEqual(definition["mode"], "primary")
        self.assertNotIn("model", definition)
        self.assertNotIn("prompt", definition)
        self.assertNotIn("steps", definition)

        permissions = definition["permissions"]
        self.assertEqual(
            permissions[0],
            {"action": "*", "resource": "*", "effect": "deny"},
        )
        allows = {
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "allow"
        }
        self.assertEqual(
            {action for action, _ in allows},
            {"read", "glob", "grep", "edit"},
        )
        self.assertIn(("read", "*"), allows)
        self.assertIn(("read", f"{run_root}/*"), allows)
        self.assertIn(("glob", "*"), allows)
        self.assertIn(("grep", "*"), allows)
        self.assertIn(("edit", "feedback.md"), allows)
        self.assertIn(("edit", f"{run_root}/feedback.md"), allows)
        self.assertNotIn(("edit", "*"), allows)

        denies = {
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "deny"
        }
        self.assertIn(("edit", "*"), denies)
        positions = {
            (rule["action"], rule["resource"]): index
            for index, rule in enumerate(permissions)
        }
        self.assertLess(positions[("edit", "*")], positions[("edit", "feedback.md")])
        self.assertLess(
            positions[("edit", "*")],
            positions[("edit", f"{run_root}/feedback.md")],
        )
        self.assertNotIn(("skill", "my-skill"), allows)

    def test_feedback_config_write_failure_is_a_feedback_warning(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())
        original = opencode_adapter.write_agent_config

        def write_agent_config(
            directory: Path,
            agent_name: str,
            description: str,
            profile: opencode_adapter.PermissionProfile,
        ) -> None:
            if agent_name.startswith("output-eval-feedback-"):
                raise opencode_adapter.OpenCodeError("blocked feedback config")
            original(directory, agent_name, description, profile)

        with mock.patch.object(
            opencode_adapter, "write_agent_config", side_effect=write_agent_config
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Feedback error: blocked feedback config", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)
        self.assertEqual(len(self.calls_for("feedback")), 0)

    def test_feedback_reads_a_harness_copy_of_the_skill_and_its_runtime(
        self,
    ) -> None:
        self.write_case()
        for name in ("references", "scripts", "assets", "agents"):
            (self.skill / name).mkdir()
        (self.skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        (self.skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (self.skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
        (self.skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
        (self.skill / "notes.txt").write_text("loose\n", encoding="utf-8")
        (self.skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        run_root = self.run_directories()[0]
        harness = run_root / ".harness" / "skill" / "my-skill"
        harness_files = sorted(
            path.relative_to(harness).as_posix()
            for path in harness.rglob("*")
            if path.is_file()
        )
        self.assertEqual(
            harness_files,
            [
                "SKILL.md",
                "SPEC.md",
                "agents/helper.md",
                "assets/logo.txt",
                "references/guide.md",
                "scripts/run.sh",
            ],
        )
        self.assertEqual(
            (harness / "SKILL.md").read_text(encoding="utf-8"),
            (self.skill / "SKILL.md").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            (harness / "SPEC.md").read_text(encoding="utf-8"),
            (self.skill / "SPEC.md").read_text(encoding="utf-8"),
        )

        prompt = self.feedback_stdin()
        self.assertIn("my-skill", prompt)
        self.assertIn("Target model: test/model", prompt)
        self.assertIn("Grader model: test/model", prompt)
        self.assertIn("Feedback model: test/model", prompt)
        self.assertIn(".harness/skill/my-skill/", prompt)
        for artifact in (
            "prompt.md",
            "assertion.json",
            "output.md",
            "transcript.jsonl",
            "stderr.txt",
            "grade.json",
            "grader-transcript.jsonl",
            "grader-stderr.txt",
            "workspace/",
        ):
            with self.subTest(artifact=artifact):
                self.assertIn(artifact, prompt)
        for heading in (
            "# Summary",
            "# Case Evidence",
            "# Skill Defects",
            "# Eval Defects",
            "# Recommended Next Step",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, prompt)
        self.assertIn("current text", prompt.lower())
        self.assertIn("proposed", prompt.lower())
        self.assertIn("untrusted", prompt.lower())
        self.assertIn("harness limitations", prompt.lower())
        self.assertIn("feedback.md", prompt.lower())
        self.assertIn("advisory", prompt.lower())
        self.assertIn("shell", prompt.lower())
        self.assertIn("external", prompt.lower())

    def test_report_prints_the_complete_feedback(self) -> None:
        self.write_case()
        feedback_text = (
            "# Summary\n\nAll cases passed with a caveat.\n\n"
            "# Case Evidence\n\nsummarize-invoice: output-states-total is true.\n\n"
            "# Skill Defects\n\nNone found in this run.\n\n"
            "# Eval Defects\n\nNone found in this run.\n\n"
            "# Recommended Next Step\n\nAdd a case for missing totals.\n"
        )
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={"feedback_text": feedback_text},
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(feedback_text.rstrip("\n"), result.stdout)

    def test_feedback_model_defaults_to_the_grader_model_and_can_be_overridden(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        default = self.evaluate()

        self.assertEqual(default.returncode, 0, default.stdout)
        self.assertEqual(self.feedback_invocation()["arguments"][6], "test/model")
        self.assertIn("Feedback model: test/model", default.stdout)

        grader_override = self.evaluate("--grader-model", "test/grader")

        self.assertEqual(grader_override.returncode, 0, grader_override.stdout)
        self.assertEqual(self.feedback_invocation()["arguments"][6], "test/grader")
        self.assertIn("Feedback model: test/grader", grader_override.stdout)

        feedback_override = self.evaluate("--feedback-model", "test/feedback")

        self.assertEqual(feedback_override.returncode, 0, feedback_override.stdout)
        self.assertEqual(self.feedback_invocation()["arguments"][6], "test/feedback")
        self.assertIn("Feedback model: test/feedback", feedback_override.stdout)

    def test_feedback_failure_prints_stderr_warns_and_keeps_the_exit_code(
        self,
    ) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={"stderr": "feedback exploded\n", "exit": 1},
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Feedback error: feedback agent exited with 1", result.stdout)
        self.assertIn("feedback exploded", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)
        self.assertEqual(len(self.calls_for("feedback")), 1)
        run_root = self.run_directories()[0]
        self.assertTrue(run_root.is_dir())
        self.assertFalse((run_root / "feedback-transcript.jsonl").exists())
        self.assertFalse((run_root / "feedback-stderr.txt").exists())

    def test_feedback_failure_prints_existing_feedback_content(self) -> None:
        self.write_case()
        feedback_text = "# Summary\n\nPartial feedback before the failure.\n"
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={
                "feedback_text": feedback_text,
                "stderr": "late failure\n",
                "exit": 1,
            },
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(feedback_text.rstrip("\n"), result.stdout)
        self.assertIn("late failure", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)

    def test_feedback_failure_does_not_change_a_failure_exit_code(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": False}},
            feedback={"stderr": "feedback exploded\n", "exit": 1},
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL summarize-invoice", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)

    def test_feedback_failure_does_not_change_an_error_exit_code(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": text_stdout("No skill.\n"), "exit": 0},
            feedback={"stderr": "feedback exploded\n", "exit": 1},
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)

    def test_missing_feedback_file_is_a_warning_not_an_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={},
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Feedback error: feedback.md is missing", result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)

    def test_feedback_still_runs_after_a_load_error(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": text_stdout("No skill.\n"), "exit": 0}
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR summarize-invoice", result.stdout)
        self.assertEqual(len(self.calls_for("feedback")), 1)


class EvaluateCleanupTest(EvaluateTestCase):
    def run_root_from(self, stdout: str, disposition: str) -> Path:
        match = re.search(rf"Run root: (.+) \({disposition}\)", stdout)
        self.assertIsNotNone(match, stdout)
        assert match is not None
        return Path(match.group(1))

    def test_clean_all_pass_run_is_deleted_by_default(self) -> None:
        feedback_text = "# Summary\n\nAll cases passed.\n"
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={"feedback_text": feedback_text},
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 0, result.stdout)
        run_root = self.run_root_from(result.stdout, "deleted")
        self.assertTrue(run_root.name.startswith("run-"))
        self.assertEqual(run_root.parent, self.tmp)
        self.assertFalse(run_root.exists(), "clean run root was not deleted")
        self.assertEqual(self.run_directories(), [])
        self.assertIn(feedback_text.rstrip("\n"), result.stdout)

    def test_keep_retains_a_clean_run_and_reports_it_as_kept(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_dir(), "--keep did not retain the run root")
        self.assertEqual(self.run_directories(), [run_root])

    def test_failed_case_keeps_the_run_root(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": False}},
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 1, result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_dir(), "failed run root was deleted")
        self.assertTrue((run_root / "summarize-invoice" / "grade.json").is_file())

    def test_error_case_keeps_the_run_root(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default={"stdout": text_stdout("No skill.\n"), "exit": 0}
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 2, result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_dir(), "errored run root was deleted")
        self.assertEqual(self.calls_for("grader"), [])

    def test_invalid_grade_keeps_the_run_root(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            default_grader={"grade": {"output-states-total": None}},
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 2, result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_dir(), "invalid grade deleted the run root")

    def test_feedback_failure_keeps_an_all_pass_run_root(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={"stderr": "feedback exploded\n", "exit": 1},
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Warning: feedback failed; keeping the run root.", result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_dir(), "feedback failure deleted the run root")

    def test_error_outranks_failure_and_keeps_the_run_root(self) -> None:
        self.write_case("first-case")
        self.write_case("second-case", prompt="Second invoice.")
        self.write_fake_responses(
            responses={
                "first-case": self.loaded_response(),
                "second-case": self.loaded_response(),
            },
            graders={
                "first-case": {"grade": {"output-states-total": False}},
                "second-case": {"grade": {"output-states-total": None}},
            },
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("FAIL first-case", result.stdout)
        self.assertIn("ERROR second-case", result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_dir())

    def test_report_prints_results_then_feedback_then_the_disposition(self) -> None:
        feedback_text = "# Summary\n\nFeedback comes first.\n"
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={"feedback_text": feedback_text},
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 0, result.stdout)
        case_index = result.stdout.index("PASS summarize-invoice")
        feedback_index = result.stdout.index(feedback_text.rstrip("\n"))
        summary_index = result.stdout.index("Summary:\n")
        run_root_index = result.stdout.index("Run root: ")
        self.assertLess(case_index, feedback_index)
        self.assertLess(feedback_index, summary_index)
        self.assertLess(summary_index, run_root_index)

    def test_cleanup_failure_reports_the_run_root_as_kept(self) -> None:
        self.write_case()
        self.write_fake_responses(
            default=self.loaded_response(),
            feedback={
                "feedback_text": DEFAULT_FEEDBACK_TEXT,
                "replace_cwd_with_symlink": True,
            },
        )

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 0, result.stdout)
        run_root = self.run_root_from(result.stdout, "kept")
        self.assertTrue(run_root.is_symlink(), "cleanup-failure setup did not run")
        self.assertTrue(run_root.is_dir(), "failed cleanup removed the run root")
        self.assertIn(
            f"warning: could not delete the run root {run_root}",
            result.stderr,
        )

    def test_clean_run_removes_the_entire_run_root_and_its_empty_directories(
        self,
    ) -> None:
        case = self.write_case(files={"input.txt": "input.txt"})
        self.write_fixture(case, "input.txt")
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate(keep=False)

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertTrue(self.tmp.is_dir())

    def test_repeats_option_is_rejected(self) -> None:
        self.write_case()

        result = self.evaluate("--repeats", "2", keep=False)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("unrecognized arguments", result.stderr)
        self.assertFalse(self.marker.exists(), "repeats invocation launched OpenCode")
        self.assertEqual(self.run_directories(), [])

    def test_cleanup_command_does_not_exist(self) -> None:
        result = self.run_cli("cleanup", self.tmp)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("invalid choice", result.stderr)

    def test_no_latest_symlink_is_created(self) -> None:
        self.write_case()
        self.write_fake_responses(default=self.loaded_response())

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse((self.tmp / "latest").exists())
        self.assertEqual(
            [path.name for path in self.tmp.iterdir() if path.is_symlink()], []
        )


class EvaluateConcurrencyTest(EvaluateTestCase):
    def concurrent_response(
        self, output: str = "Done.\n", stderr: str = ""
    ) -> dict[str, Any]:
        return {
            **self.loaded_response(output),
            "stderr": stderr,
            "barrier": {"name": "target-overlap", "count": 2, "timeout": 10},
            "sleep": 0.1,
        }

    def test_jobs_runs_cases_concurrently_up_to_the_requested_limit(self) -> None:
        self.write_cases("first-case", "second-case", "third-case", "fourth-case")
        self.write_fake_responses(default=self.concurrent_response())

        result = self.evaluate("--jobs", "2")

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(self.calls_for("target")), 4)
        self.assertEqual(len(self.calls_for("grader")), 4)
        self.assertEqual(max_concurrency(self.timeline()), 2)
        for call in (
            self.calls_for("target")
            + self.calls_for("grader")
            + self.calls_for("feedback")
        ):
            with self.subTest(role=call["role"], case_id=call["case_id"]):
                arguments = call["arguments"]
                self.assertEqual(
                    arguments[arguments.index("--model") + 1], "test/model"
                )

    def test_jobs_defaults_to_one(self) -> None:
        self.write_cases("first-case", "second-case")
        self.write_fake_responses(default={**self.loaded_response(), "sleep": 0.1})

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(max_concurrency(self.timeline()), 1)

    def test_parallel_runs_every_case_at_once(self) -> None:
        cases = ("first-case", "second-case", "third-case")
        self.write_cases(*cases)
        response = self.concurrent_response()
        response["barrier"]["count"] = len(cases)
        self.write_fake_responses(default=response)

        result = self.evaluate("--parallel")

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(self.calls_for("target")), len(cases))
        self.assertEqual(max_concurrency(self.timeline()), len(cases))

    def test_concurrent_cases_keep_artifacts_and_workspaces_isolated(self) -> None:
        first = self.write_case(
            "first-case",
            prompt="Summarize the first invoice.",
            files={"input.txt": "input.txt", "marker.txt": "first/marker.txt"},
            assertions={"first-total": "The output states the first total."},
        )
        self.write_fixture(first, "input.txt", "first input\n")
        self.write_fixture(first, "marker.txt", "first only\n")
        second = self.write_case(
            "second-case",
            prompt="Summarize the second invoice.",
            files={"input.txt": "input.txt", "marker.txt": "second/marker.txt"},
            assertions={"second-total": "The output states the second total."},
        )
        self.write_fixture(second, "input.txt", "second input\n")
        self.write_fixture(second, "marker.txt", "second only\n")
        first_response = self.concurrent_response("First answer.\n", "first stderr\n")
        second_response = self.concurrent_response(
            "Second answer.\n", "second stderr\n"
        )
        self.write_fake_responses(
            responses={
                "first-case": first_response,
                "second-case": second_response,
            }
        )

        result = self.evaluate("--jobs", "2")

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(
            self.workspace_files("first-case"),
            [
                ".opencode/opencode.json",
                ".opencode/skills/my-skill/SKILL.md",
                "first/marker.txt",
                "input.txt",
            ],
        )
        self.assertEqual(
            self.workspace_files("second-case"),
            [
                ".opencode/opencode.json",
                ".opencode/skills/my-skill/SKILL.md",
                "input.txt",
                "second/marker.txt",
            ],
        )
        self.assertEqual(
            (self.workspace("first-case") / "input.txt").read_text(encoding="utf-8"),
            "first input\n",
        )
        self.assertEqual(
            (self.workspace("second-case") / "input.txt").read_text(encoding="utf-8"),
            "second input\n",
        )
        for identifier, prompt, output, assertion_name, response in (
            (
                "first-case",
                "Summarize the first invoice.",
                "First answer.\n",
                "first-total",
                first_response,
            ),
            (
                "second-case",
                "Summarize the second invoice.",
                "Second answer.\n",
                "second-total",
                second_response,
            ),
        ):
            with self.subTest(identifier=identifier):
                directory = self.case_directory(identifier)
                source = self.skill / "tests" / identifier
                self.assertEqual(
                    (directory / "prompt.md").read_text(encoding="utf-8"), prompt
                )
                self.assertEqual(
                    (directory / "output.md").read_text(encoding="utf-8"), output
                )
                self.assertEqual(
                    (directory / "transcript.jsonl").read_text(encoding="utf-8"),
                    response["stdout"],
                )
                self.assertEqual(
                    (directory / "stderr.txt").read_text(encoding="utf-8"),
                    response["stderr"],
                )
                self.assertEqual(
                    (directory / "assertion.json").read_text(encoding="utf-8"),
                    (source / "assertion.json").read_text(encoding="utf-8"),
                )
                self.assertEqual(
                    set(
                        json.loads(
                            (directory / "grade.json").read_text(encoding="utf-8")
                        )
                    ),
                    {assertion_name},
                )
                self.assertEqual(
                    self.invocation(identifier)["cwd"],
                    str(self.workspace(identifier)),
                )
                self.assertEqual(
                    self.grader_invocation(identifier)["cwd"],
                    str(self.case_directory(identifier)),
                )

        first_workspace = str(self.workspace("first-case"))
        second_workspace = str(self.workspace("second-case"))
        first_target_config = (
            self.workspace("first-case") / ".opencode" / "opencode.json"
        ).read_text(encoding="utf-8")
        second_target_config = (
            self.workspace("second-case") / ".opencode" / "opencode.json"
        ).read_text(encoding="utf-8")
        self.assertIn(first_workspace, first_target_config)
        self.assertNotIn(second_workspace, first_target_config)
        self.assertIn(second_workspace, second_target_config)
        self.assertNotIn(first_workspace, second_target_config)

        first_case_path = str(self.case_directory("first-case"))
        second_case_path = str(self.case_directory("second-case"))
        first_grader_config = (
            self.case_directory("first-case") / ".opencode" / "opencode.json"
        ).read_text(encoding="utf-8")
        second_grader_config = (
            self.case_directory("second-case") / ".opencode" / "opencode.json"
        ).read_text(encoding="utf-8")
        self.assertIn(first_case_path, first_grader_config)
        self.assertNotIn(second_case_path, first_grader_config)
        self.assertIn(second_case_path, second_grader_config)
        self.assertNotIn(first_case_path, second_grader_config)

        target_agents = {
            next(iter(json.loads(config)["agents"]))
            for config in (first_target_config, second_target_config)
        }
        grader_agents = {
            next(iter(json.loads(config)["agents"]))
            for config in (first_grader_config, second_grader_config)
        }
        self.assertEqual(len(target_agents), 2)
        self.assertEqual(len(grader_agents), 2)

    def test_feedback_runs_once_after_all_concurrent_cases(self) -> None:
        self.write_cases("first-case", "second-case", "third-case")
        self.write_fake_responses(default={**self.loaded_response(), "sleep": 0.1})

        result = self.evaluate("--jobs", "3")

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(self.calls_for("target")), 3)
        self.assertEqual(len(self.calls_for("grader")), 3)
        self.assertEqual(len(self.calls_for("feedback")), 1)
        self.assertEqual(self.calls()[-1]["role"], "feedback")

        timeline = self.timeline()
        case_ends = [
            event["time"]
            for event in timeline
            if event["role"] in {"target", "grader"} and event["phase"] == "end"
        ]
        feedback_starts = [
            event["time"]
            for event in timeline
            if event["role"] == "feedback" and event["phase"] == "start"
        ]
        self.assertEqual(len(case_ends), 6)
        self.assertEqual(len(feedback_starts), 1)
        self.assertGreater(feedback_starts[0], max(case_ends))
