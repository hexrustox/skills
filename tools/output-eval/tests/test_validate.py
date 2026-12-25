"""Tests for the validate command, driven through the CLI."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from output_eval_support import fake_opencode_environment, run_cli

JsonPayload = str | dict[str, Any] | list[Any]


class ValidateTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self._case_counter = 0
        self.skill = self.temp / "repo" / "src" / "my-skill"
        (self.skill / "tests").mkdir(parents=True)
        (self.skill / "SKILL.md").write_text(
            "---\nname: my-skill\ndescription: Summarize invoices.\n---\n",
            encoding="utf-8",
        )
        (self.skill / "SPEC.md").write_text(
            "# my-skill\n\n## Trigger\n\n**Fire when:**\n"
            "- the user asks for an invoice summary\n\n"
            "**Do not fire when:**\n- the user asks to pay an invoice\n\n"
            "## Job\n\nProduce a summary with the total.\n\n"
            "## Non-goals\n\n- Paying invoices.\n",
            encoding="utf-8",
        )

    def next_case_id(self) -> str:
        self._case_counter += 1
        return f"case-{self._case_counter}"

    def clear_cases(self) -> None:
        for entry in (self.skill / "tests").iterdir():
            if entry.is_dir():
                shutil.rmtree(entry)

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

    def write_raw(self, path: Path, payload: JsonPayload) -> None:
        if not isinstance(payload, str):
            payload = json.dumps(payload)
        path.write_text(payload, encoding="utf-8")

    def write_fixture(
        self, case: Path, source: str, content: str = "fixture\n"
    ) -> Path:
        path = case / "files" / source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_cli(
        self,
        *arguments: str | Path,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return run_cli(*arguments, cwd=self.temp, env=env)

    def assert_rejected(
        self,
        *message_parts: str,
        skill: Path | None = None,
        cases: Path | str | None = None,
        cwd: Path | None = None,
    ) -> None:
        arguments: list[str | Path] = ["validate", skill or self.skill]
        if cases is not None:
            arguments.extend(("--cases", cases))
        result = run_cli(*arguments, cwd=cwd or self.temp)

        self.assertEqual(result.returncode, 2, result.stdout)
        for part in message_parts:
            self.assertIn(part, result.stderr)


class ValidateSuccessTest(ValidateTestCase):
    def test_valid_suite_prints_summary(self) -> None:
        self.write_case()

        result = self.run_cli("validate", self.skill)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Skill: my-skill", result.stdout)
        self.assertIn("Cases: 1", result.stdout)
        self.assertIn("Assertions: 1", result.stdout)
        self.assertIn("Fixtures: 0", result.stdout)

    def test_summary_counts_cases_assertions_and_fixtures(self) -> None:
        first = self.write_case(
            files={"invoice.txt": "invoice.txt", "notes.md": "notes.md"}
        )
        self.write_fixture(first, "invoice.txt")
        self.write_fixture(first, "notes.md")
        second = self.write_case(
            "summarize-second-invoice",
            prompt="Summarize the invoice in second.txt.",
            files={"second.txt": "input/second.txt"},
            assertions={
                "output-states-total": "The output states the invoice total.",
                "output-names-vendor": "The output names the vendor.",
            },
        )
        self.write_fixture(second, "second.txt")

        result = self.run_cli("validate", self.skill)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 2", result.stdout)
        self.assertIn("Assertions: 3", result.stdout)
        self.assertIn("Fixtures: 3", result.stdout)

    def test_loose_files_in_tests_are_ignored(self) -> None:
        self.write_case()
        (self.skill / "tests" / "description-trigger.json").write_text(
            "{}", encoding="utf-8"
        )
        (self.skill / "tests" / "README.md").write_text(
            "Case data lives in directories.\n", encoding="utf-8"
        )

        result = self.run_cli("validate", self.skill)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 1", result.stdout)

    def test_reserved_names_below_the_workspace_root_are_allowed(self) -> None:
        case = self.write_case(
            files={
                "input.txt": "docs/AGENTS.md",
                "config.json": "docs/opencode.json",
                "notes.txt": "docs/CLAUDE.md",
            }
        )
        self.write_fixture(case, "input.txt")
        self.write_fixture(case, "config.json")
        self.write_fixture(case, "notes.txt")

        result = self.run_cli("validate", self.skill)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Fixtures: 3", result.stdout)

    def test_unlisted_fixture_files_are_ignored(self) -> None:
        case = self.write_case(files={"vendor/input.txt": "docs/input.txt"})
        self.write_fixture(case, "vendor/input.txt")
        self.write_fixture(case, "unused.txt")

        result = self.run_cli("validate", self.skill)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Fixtures: 1", result.stdout)

    def test_cases_option_reads_cases_from_another_directory(self) -> None:
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)

        result = self.run_cli("validate", self.skill, "--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 1", result.stdout)

    def test_cases_option_ignores_the_skill_tests_directory(self) -> None:
        (self.skill / "tests" / "broken").mkdir()
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)

        result = self.run_cli("validate", self.skill, "--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 1", result.stdout)

    def test_relative_cases_path_is_resolved_from_the_working_directory(self) -> None:
        self.write_case(root=self.temp / "external-cases")

        result = self.run_cli("validate", self.skill, "--cases", "external-cases")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 1", result.stdout)

    def test_skill_without_tests_directory_validates_with_cases_option(self) -> None:
        (self.skill / "tests").rmdir()
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)

        result = self.run_cli("validate", self.skill, "--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 1", result.stdout)

    def test_validation_never_launches_opencode(self) -> None:
        self.write_case()
        marker, env = fake_opencode_environment(self.temp)

        result = self.run_cli("validate", self.skill, env=env)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(marker.exists(), "validation launched OpenCode")


class ValidateSuiteRejectionTest(ValidateTestCase):
    def test_missing_skill_directory_is_rejected(self) -> None:
        missing = self.temp / "repo" / "src" / "missing-skill"

        self.assert_rejected(
            "skill directory not found", "missing-skill", skill=missing
        )

    def test_missing_skill_manifest_is_rejected(self) -> None:
        (self.skill / "SKILL.md").unlink()

        self.assert_rejected("SKILL.md")

    def test_skill_manifest_directory_is_rejected(self) -> None:
        (self.skill / "SKILL.md").unlink()
        (self.skill / "SKILL.md").mkdir()

        self.assert_rejected("SKILL.md")

    def test_missing_spec_is_rejected(self) -> None:
        (self.skill / "SPEC.md").unlink()

        self.assert_rejected("SPEC.md")

    def test_missing_tests_directory_is_rejected(self) -> None:
        (self.skill / "tests").rmdir()

        self.assert_rejected("no output-eval cases", "tests")

    def test_tests_path_that_is_a_file_is_rejected(self) -> None:
        (self.skill / "tests").rmdir()
        (self.skill / "tests").write_text("not a directory\n", encoding="utf-8")

        self.assert_rejected("tests", "must be a directory")

    def test_tests_directory_without_case_directories_is_rejected(self) -> None:
        (self.skill / "tests" / "description-trigger.json").write_text(
            "{}", encoding="utf-8"
        )

        self.assert_rejected("no output-eval cases")

    def test_missing_default_tests_directory_suggests_the_cases_option(self) -> None:
        (self.skill / "tests").rmdir()

        self.assert_rejected("--cases")

    def test_missing_cases_directory_is_rejected(self) -> None:
        cases = self.temp / "missing-cases"

        self.assert_rejected("no output-eval cases", str(cases), cases=cases)

    def test_cases_path_that_is_a_file_is_rejected(self) -> None:
        cases = self.temp / "cases.txt"
        cases.write_text("not a directory\n", encoding="utf-8")

        self.assert_rejected("must be a directory", cases=cases)

    def test_cases_option_still_requires_the_spec(self) -> None:
        (self.skill / "SPEC.md").unlink()
        cases = self.temp / "external" / "cases"
        self.write_case(root=cases)

        self.assert_rejected("SPEC.md", cases=cases)

    def test_defective_case_under_cases_option_is_rejected(self) -> None:
        cases = self.temp / "external" / "cases"
        (cases / "broken").mkdir(parents=True)

        self.assert_rejected("broken", "missing eval.json", cases=cases)

    def test_non_kebab_case_case_directory_is_rejected(self) -> None:
        (self.skill / "tests" / "Bad_Case").mkdir()

        self.assert_rejected("Bad_Case", "kebab-case")

    def test_missing_eval_file_is_rejected(self) -> None:
        case = self.write_case()
        (case / "eval.json").unlink()

        self.assert_rejected("summarize-invoice", "missing eval.json")

    def test_missing_assertion_file_is_rejected(self) -> None:
        case = self.write_case()
        (case / "assertion.json").unlink()

        self.assert_rejected("summarize-invoice", "missing assertion.json")

    def test_unknown_case_file_is_rejected(self) -> None:
        case = self.write_case()
        (case / "notes.txt").write_text("stale\n", encoding="utf-8")

        self.assert_rejected("summarize-invoice", "unknown file", "notes.txt")

    def test_unknown_case_directory_is_rejected(self) -> None:
        case = self.write_case()
        (case / "output").mkdir()

        self.assert_rejected("summarize-invoice", "unknown file", "output")

    def test_fixture_path_that_is_a_file_is_rejected(self) -> None:
        case = self.write_case()
        (case / "files").write_text("not a directory\n", encoding="utf-8")

        self.assert_rejected("summarize-invoice", "files", "must be a directory")

    def test_symlinked_fixture_directory_is_rejected(self) -> None:
        case = self.write_case()
        real = self.temp / "real-files"
        real.mkdir()
        os.symlink(real, case / "files")

        self.assert_rejected("summarize-invoice", "files", "must be a directory")

    def test_malformed_case_is_not_skipped_when_another_case_is_valid(
        self,
    ) -> None:
        self.write_case()
        (self.skill / "tests" / "broken").mkdir()

        self.assert_rejected("broken", "missing eval.json")

    def test_rejected_validation_never_launches_opencode(self) -> None:
        marker, env = fake_opencode_environment(self.temp)

        result = self.run_cli("validate", self.skill, env=env)

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertFalse(marker.exists(), "validation launched OpenCode")


class ValidateEvalDocumentRejectionTest(ValidateTestCase):
    def test_invalid_json_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", "{ not json")

        self.assert_rejected("summarize-invoice", "eval.json", "invalid JSON")

    def test_non_standard_json_constants_are_rejected(self) -> None:
        for name, constant in (("nan", "NaN"), ("infinity", "Infinity")):
            with self.subTest(constant=constant):
                self.clear_cases()
                case = self.write_case(name)
                self.write_raw(
                    case / "eval.json",
                    f'{{"prompt": {constant}, "files": {{}}}}',
                )

                self.assert_rejected("eval.json", "invalid JSON", constant)

    def test_non_utf8_eval_file_is_rejected(self) -> None:
        case = self.write_case()
        (case / "eval.json").write_bytes(b"\xff\xfe")

        self.assert_rejected("summarize-invoice", "eval.json", "UTF-8")

    def test_eval_document_must_be_an_object(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", ["not", "an", "object"])

        self.assert_rejected("summarize-invoice", "eval.json", "JSON object")

    def test_missing_prompt_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", {"files": {}})

        self.assert_rejected("summarize-invoice", "missing", "prompt")

    def test_missing_files_field_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", {"prompt": "Summarize input.txt."})

        self.assert_rejected("summarize-invoice", "missing", "files")

    def test_unknown_eval_field_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(
            case / "eval.json",
            {"prompt": "Summarize input.txt.", "files": {}, "notes": "typo"},
        )

        self.assert_rejected("summarize-invoice", "unknown", "notes")

    def test_duplicate_prompt_key_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(
            case / "eval.json",
            '{"prompt": "One", "prompt": "Two", "files": {}}',
        )

        self.assert_rejected("summarize-invoice", "duplicate key", "prompt")

    def test_duplicate_files_key_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(
            case / "eval.json",
            '{"prompt": "Summarize input.txt.",'
            ' "files": {"input.txt": "input.txt", "input.txt": "other.txt"}}',
        )

        self.assert_rejected("summarize-invoice", "duplicate key", "input.txt")

    def test_non_string_prompt_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", {"prompt": 42, "files": {}})

        self.assert_rejected("summarize-invoice", "prompt", "string")

    def test_empty_prompt_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", {"prompt": "", "files": {}})

        self.assert_rejected("summarize-invoice", "prompt", "empty")

    def test_whitespace_only_prompt_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "eval.json", {"prompt": "   \n", "files": {}})

        self.assert_rejected("summarize-invoice", "prompt", "empty")

    def test_non_object_files_field_is_rejected(self) -> None:
        for name, value in (
            ("case-array", []),
            ("case-string", "input.txt"),
            ("case-null", None),
            ("case-number", 42),
        ):
            with self.subTest(value=value):
                case = self.write_case(name)
                self.write_raw(
                    case / "eval.json",
                    {"prompt": "Summarize input.txt.", "files": value},
                )

                self.assert_rejected("files", "object")


class ValidateFixtureRejectionTest(ValidateTestCase):
    def assert_fixture_rejected(
        self,
        files: JsonPayload,
        *message_parts: str,
    ) -> None:
        self.clear_cases()
        self.write_case(self.next_case_id(), files=files)
        self.assert_rejected(*message_parts)

    def test_missing_fixture_source_is_rejected(self) -> None:
        self.assert_fixture_rejected(
            {"input.txt": "input.txt"},
            "fixture source not found",
            "files/input.txt",
        )

    def test_fixture_directory_without_the_mapped_source_is_rejected(self) -> None:
        case = self.write_case(files={"input.txt": "input.txt"})
        self.write_fixture(case, "unused.txt")

        self.assert_rejected("fixture source not found", "files/input.txt")

    def test_fixture_source_directory_is_rejected(self) -> None:
        case = self.write_case(files={"nested": "nested"})
        (case / "files" / "nested").mkdir(parents=True)

        self.assert_rejected(
            "summarize-invoice",
            "fixture source is not a regular file",
            "files/nested",
        )

    def test_absolute_fixture_source_is_rejected(self) -> None:
        self.assert_fixture_rejected(
            {"/etc/passwd": "input.txt"},
            "fixture source",
            "/etc/passwd",
            "canonical relative path",
        )

    def test_dot_fixture_source_is_rejected(self) -> None:
        for source in (".", "./input.txt", "nested/./input.txt"):
            with self.subTest(source=source):
                self.assert_fixture_rejected(
                    {source: "input.txt"},
                    "fixture source",
                    "canonical relative path",
                )

    def test_parent_fixture_source_is_rejected(self) -> None:
        for source in ("..", "../secret.txt", "nested/../input.txt"):
            with self.subTest(source=source):
                self.assert_fixture_rejected(
                    {source: "input.txt"},
                    "fixture source",
                    "canonical relative path",
                )

    def test_empty_or_repeated_separator_fixture_source_is_rejected(self) -> None:
        for source in ("", "nested//input.txt", "nested/"):
            with self.subTest(source=source):
                self.assert_fixture_rejected(
                    {source: "input.txt"},
                    "fixture source",
                    "canonical relative path",
                )

    def test_symlinked_fixture_source_is_rejected(self) -> None:
        case = self.write_case(files={"link.txt": "input.txt"})
        (case / "files").mkdir()
        (case / "files" / "real.txt").write_text("fixture\n", encoding="utf-8")
        os.symlink("real.txt", case / "files" / "link.txt")

        self.assert_rejected(
            "summarize-invoice",
            "fixture source is a symlink",
            "files/link.txt",
        )

    def test_fixture_source_through_symlinked_parent_is_rejected(self) -> None:
        case = self.write_case(files={"vendor/input.txt": "input.txt"})
        outside = self.temp / "outside"
        outside.mkdir()
        (outside / "input.txt").write_text("fixture\n", encoding="utf-8")
        (case / "files").mkdir()
        os.symlink(outside, case / "files" / "vendor")

        self.assert_rejected(
            "summarize-invoice",
            "fixture source is a symlink",
            "files/vendor/input.txt",
        )

    def test_absolute_fixture_destination_is_rejected(self) -> None:
        self.assert_fixture_rejected(
            {"input.txt": "/tmp/escape.txt"},
            "fixture destination",
            "/tmp/escape.txt",
            "canonical relative path",
        )

    def test_dot_fixture_destination_is_rejected(self) -> None:
        for destination in (".", "./input.txt", "docs/./input.txt"):
            with self.subTest(destination=destination):
                self.assert_fixture_rejected(
                    {"input.txt": destination},
                    "fixture destination",
                    "canonical relative path",
                )

    def test_parent_fixture_destination_is_rejected(self) -> None:
        for destination in ("..", "../escape.txt", "docs/../escape.txt"):
            with self.subTest(destination=destination):
                self.assert_fixture_rejected(
                    {"input.txt": destination},
                    "fixture destination",
                    "canonical relative path",
                )

    def test_empty_or_repeated_separator_fixture_destination_is_rejected(
        self,
    ) -> None:
        for destination in ("", "docs//input.txt", "docs/"):
            with self.subTest(destination=destination):
                self.assert_fixture_rejected(
                    {"input.txt": destination},
                    "fixture destination",
                    "canonical relative path",
                )

    def test_non_string_fixture_destination_is_rejected(self) -> None:
        for destination in (42, None, ["input.txt"], {"path": "input.txt"}):
            with self.subTest(destination=destination):
                self.assert_fixture_rejected(
                    {"input.txt": destination},
                    "files destination",
                    "input.txt",
                    "must be a string",
                )

    def test_reserved_fixture_destinations_are_rejected(self) -> None:
        reserved = (
            "opencode.json",
            "opencode.jsonc",
            ".opencode",
            ".opencode/agents/target.json",
            "AGENTS.md",
            "CLAUDE.md",
        )
        for destination in reserved:
            with self.subTest(destination=destination):
                self.assert_fixture_rejected(
                    {"input.txt": destination},
                    "fixture destination is reserved",
                    destination,
                )

    def test_duplicate_fixture_destinations_are_rejected(self) -> None:
        case = self.write_case(files={"one.txt": "same.txt", "two.txt": "same.txt"})
        self.write_fixture(case, "one.txt")
        self.write_fixture(case, "two.txt")

        self.assert_rejected(
            "summarize-invoice",
            "fixture destinations collide",
            "same.txt",
        )

    def test_prefix_colliding_fixture_destinations_are_rejected(self) -> None:
        for file_map in (
            {"one.txt": "notes", "two.txt": "notes/summary.md"},
            {"one.txt": "notes/summary.md", "two.txt": "notes"},
        ):
            with self.subTest(file_map=file_map):
                self.clear_cases()
                case = self.write_case(self.next_case_id(), files=file_map)
                self.write_fixture(case, "one.txt")
                self.write_fixture(case, "two.txt")

                self.assert_rejected(
                    "fixture destinations collide",
                    "notes",
                    "notes/summary.md",
                )


class ValidateAssertionRejectionTest(ValidateTestCase):
    def assert_assertions_rejected(
        self,
        assertions: JsonPayload,
        *message_parts: str,
    ) -> None:
        self.write_case(assertions=assertions)
        self.assert_rejected(*message_parts)

    def test_invalid_assertion_json_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(case / "assertion.json", "{ not json")

        self.assert_rejected("summarize-invoice", "assertion.json", "invalid JSON")

    def test_non_utf8_assertion_file_is_rejected(self) -> None:
        case = self.write_case()
        (case / "assertion.json").write_bytes(b"\xff\xfe")

        self.assert_rejected("summarize-invoice", "assertion.json", "UTF-8")

    def test_assertion_document_must_be_an_object(self) -> None:
        self.assert_assertions_rejected(
            ["The output states the total."],
            "summarize-invoice",
            "assertion.json",
            "JSON object",
        )

    def test_empty_assertion_document_is_rejected(self) -> None:
        self.assert_assertions_rejected(
            {},
            "summarize-invoice",
            "assertion.json",
            "at least one assertion",
        )

    def test_duplicate_assertion_key_is_rejected(self) -> None:
        case = self.write_case()
        self.write_raw(
            case / "assertion.json",
            '{"output-states-total": "One", "output-states-total": "Two"}',
        )

        self.assert_rejected(
            "summarize-invoice", "duplicate key", "output-states-total"
        )

    def test_non_kebab_case_assertion_names_are_rejected(self) -> None:
        for name in (
            "Output states total",
            "Output",
            "output_states_total",
            "-output-states-total",
            "output-states-total-",
            "output--states-total",
            "output.states.total",
        ):
            with self.subTest(name=name):
                self.clear_cases()
                self.assert_assertions_rejected(
                    {name: "The output states the total."},
                    "assertion name",
                    name,
                    "kebab-case",
                )

    def test_non_string_assertion_values_are_rejected(self) -> None:
        for value in (42, True, None, ["claim"], {"claim": "text"}):
            with self.subTest(value=value):
                self.clear_cases()
                self.assert_assertions_rejected(
                    {"output-states-total": value},
                    "assertion",
                    "output-states-total",
                    "must be a string",
                )

    def test_empty_assertion_values_are_rejected(self) -> None:
        for value in ("", "   ", "\n\t"):
            with self.subTest(value=value):
                self.clear_cases()
                self.assert_assertions_rejected(
                    {"output-states-total": value},
                    "assertion",
                    "output-states-total",
                    "must not be empty",
                )


class ValidateSymlinkRejectionTest(ValidateTestCase):
    def test_symlinked_tests_directory_is_rejected(self) -> None:
        real = self.temp / "real-tests"
        (self.skill / "tests").rename(real)
        os.symlink(real, self.skill / "tests")

        self.assert_rejected("tests", "symlink")

    def test_symlinked_case_directory_is_rejected(self) -> None:
        outside = self.temp / "outside-case"
        outside.mkdir()
        (outside / "eval.json").write_text(
            json.dumps({"prompt": "Summarize input.txt.", "files": {}}),
            encoding="utf-8",
        )
        (outside / "assertion.json").write_text(
            json.dumps({"output-mentions-total": "The output states the total."}),
            encoding="utf-8",
        )
        os.symlink(outside, self.skill / "tests" / "linked-case")

        self.assert_rejected("linked-case", "symlink")

    def test_symlinked_eval_file_is_rejected(self) -> None:
        case = self.write_case()
        real = self.temp / "real-eval.json"
        real.write_text(
            json.dumps({"prompt": "Summarize input.txt.", "files": {}}),
            encoding="utf-8",
        )
        (case / "eval.json").unlink()
        os.symlink(real, case / "eval.json")

        self.assert_rejected("eval.json", "symlink")

    def test_symlinked_assertion_file_is_rejected(self) -> None:
        case = self.write_case()
        real = self.temp / "real-assertion.json"
        real.write_text(
            json.dumps({"output-mentions-total": "The output states the total."}),
            encoding="utf-8",
        )
        (case / "assertion.json").unlink()
        os.symlink(real, case / "assertion.json")

        self.assert_rejected("assertion.json", "symlink")


class ValidateNulPathRejectionTest(ValidateTestCase):
    def test_nul_byte_fixture_paths_are_rejected(self) -> None:
        for file_map in (
            {"input.txt": "bad\u0000destination"},
            {"bad\u0000source": "input.txt"},
        ):
            with self.subTest(file_map=file_map):
                self.clear_cases()
                self.write_case(self.next_case_id(), files=file_map)

                self.assert_rejected("NUL")
