"""Tests for the evaluate command, driven through the CLI."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from description_trigger import cli as cli_module
from description_trigger.cases import CaseSet, load_case_set
from description_trigger.evaluate import evaluate_cases
from description_trigger.probe import ProbeError
from description_trigger_support import (
    install_fake_opencode,
    run_cli,
    skill_call_stdout,
)
from opencode_adapter import OpenCodeError

JsonPayload = str | dict[str, Any] | list[Any]
Response = dict[str, Any] | list[dict[str, Any]]

TEST_TIMEOUT = 0.2
TEST_GRACE_SECONDS = 1.0


def valid_cases() -> dict[str, Any]:
    return {
        "competitors": {
            "translate-document": "Translate a document into another language.",
            "diagnose-build-failure": "Diagnose and explain build or CI failures.",
        },
        "cases": {
            "direct-request": {
                "prompt": "Summarize this document for me.",
                "expect": True,
                "available": ["translate-document"],
            },
            "indirect-request": {
                "prompt": "I have a pile of notes and need the key points pulled out.",
                "expect": True,
                "available": ["translate-document"],
            },
            "near-miss-phrasing": {
                "prompt": "Turn these paragraphs into a short overview.",
                "expect": True,
                "available": ["translate-document"],
            },
            "adjacent-task": {
                "prompt": "Translate this document into French.",
                "expect": False,
                "available": ["translate-document"],
            },
            "out-of-scope-keyword": {
                "prompt": "Summarize why the build failed.",
                "expect": False,
                "available": ["diagnose-build-failure"],
            },
            "too-vague": {
                "prompt": "Can you help me with this?",
                "expect": False,
                "available": ["translate-document"],
            },
        },
    }


class EvaluateTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.repo = self.temp / "repo"
        self.skill = self.repo / "src" / "my-skill"
        self.default_cases = self.skill / "tests" / "description-trigger.json"
        self.tmp = self.temp / "tmp"
        self.tmp.mkdir()
        self.marker = self.temp / "opencode-launched"
        self.spec_path = self.temp / "spec.json"
        self.case_file = valid_cases()
        self.cases = self.case_file["cases"]
        self.write_skill()
        self.write_cases(self.case_file)
        self.write_spec(default={"stdout": "", "exit": 0})
        self.env = install_fake_opencode(self.temp)
        self.env["FAKE_OPENCODE_MARKER"] = str(self.marker)
        self.env["FAKE_OPENCODE_SPEC"] = str(self.spec_path)
        self.env["DESCRIPTION_TRIGGER_PROBE_ROOT"] = str(self.tmp)

    def write_skill(
        self,
        frontmatter: str | None = None,
        body: str = "# My Skill\n",
        directory: Path | None = None,
    ) -> Path:
        target = directory or self.skill
        target.mkdir(parents=True, exist_ok=True)
        if frontmatter is None:
            frontmatter = (
                "name: my-skill\n"
                "description: Summarize documents and pull out the key points."
            )
        (target / "SKILL.md").write_text(
            f"---\n{frontmatter}\n---\n{body}",
            encoding="utf-8",
        )
        return target

    def write_cases(
        self,
        payload: JsonPayload,
        path: Path | None = None,
    ) -> Path:
        path = path or self.default_cases
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def write_spec(
        self,
        *,
        prompts: dict[str, Response] | None = None,
        default: Response | None = None,
    ) -> Path:
        self.spec_path.write_text(
            json.dumps({"prompts": prompts or {}, "default": default or {}}),
            encoding="utf-8",
        )
        return self.spec_path

    def trigger_expected_cases(self, *, field: str = "id") -> None:
        self.write_spec(
            prompts={
                case["prompt"]: {
                    "stdout": skill_call_stdout("my-skill", field=field),
                }
                for case in self.cases.values()
                if case["expect"]
            },
            default={"stdout": "", "exit": 0},
        )

    def triggering_prompts(self) -> dict[str, Response]:
        return {
            case["prompt"]: {"stdout": skill_call_stdout("my-skill")}
            for case in self.cases.values()
            if case["expect"]
        }

    def run_cli(
        self,
        *arguments: str | Path,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return run_cli(*arguments, cwd=self.temp, env=env or self.env)

    def run_directories(self) -> list[Path]:
        return sorted(path for path in self.tmp.iterdir() if path.is_dir())

    def probe_directories(self) -> list[Path]:
        return sorted(
            probe
            for run in self.run_directories()
            for probe in run.iterdir()
            if probe.is_dir()
        )

    def probe_config(self, probe: Path) -> dict[str, Any]:
        return json.loads(
            (probe / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )

    def evaluate(self, *arguments: str | Path) -> subprocess.CompletedProcess[str]:
        return self.run_cli(
            "evaluate",
            self.skill,
            "--model",
            "test/model",
            *arguments,
        )


class EvaluateInvocationTest(EvaluateTestCase):
    def test_model_is_required(self) -> None:
        result = self.run_cli("evaluate", self.skill)

        self.assertEqual(result.returncode, 2)
        self.assertIn("--model", result.stderr)
        self.assertFalse(self.marker.exists(), "missing model launched OpenCode")

    def test_invalid_case_file_exits_2_without_launching_opencode(self) -> None:
        self.write_cases("{ not json")

        result = self.evaluate()

        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid JSON", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.probe_directories(), [])

    def test_skill_without_manifest_is_evaluated_as_probe_errors(self) -> None:
        (self.skill / "SKILL.md").unlink()

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("Error: 6", result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertEqual(len(self.probe_directories()), len(self.cases))

    def test_hidden_skill_is_evaluated(self) -> None:
        self.write_skill(
            frontmatter=(
                "name: my-skill\n"
                "description: Summarize documents and pull out the key points.\n"
                "disable-model-invocation: true"
            )
        )
        self.trigger_expected_cases()

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.marker.exists(), "evaluation skipped the probes")

    def test_case_file_below_coverage_minimum_is_evaluated(self) -> None:
        self.cases = {
            "direct-request": {
                "prompt": "Summarize this document for me.",
                "expect": True,
                "available": ["translate-document"],
            },
            "adjacent-task": {
                "prompt": "Translate this document into French.",
                "expect": False,
                "available": ["translate-document"],
            },
        }
        self.case_file = {
            "competitors": {
                "translate-document": "Translate a document into another language."
            },
            "cases": self.cases,
        }
        self.write_cases(self.case_file)
        self.trigger_expected_cases()

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 2", result.stdout)

    def test_empty_case_file_exits_2_without_launching_opencode(self) -> None:
        self.write_cases(
            {
                "competitors": {
                    "translate-document": "Translate a document into another language."
                },
                "cases": {},
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2)
        self.assertIn("no cases", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.probe_directories(), [])

    def test_invalid_case_schema_exits_2_without_launching_opencode(self) -> None:
        self.cases["direct-request"]["expect"] = "true"
        self.write_cases(self.case_file)

        result = self.evaluate()

        self.assertEqual(result.returncode, 2)
        self.assertIn("must be a JSON boolean", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.probe_directories(), [])

    def test_missing_skill_directory_exits_2_without_launching_opencode(self) -> None:
        cases = self.write_cases(self.case_file, self.temp / "outside" / "cases.json")
        self.skill.rename(self.temp / "gone")

        result = self.evaluate("--cases", cases)

        self.assertEqual(result.returncode, 2)
        self.assertIn("skill directory not found", result.stderr)
        self.assertFalse(self.marker.exists(), "preflight launched OpenCode")
        self.assertEqual(self.probe_directories(), [])

    def test_explicit_case_path_is_used(self) -> None:
        cases = self.write_cases(self.case_file, self.temp / "outside" / "cases.json")
        self.trigger_expected_cases()

        result = self.evaluate("--cases", cases)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"Case path: {cases}", result.stdout)

    def test_unusable_probe_root_exits_2_without_launching_a_probe(self) -> None:
        root_file = self.temp / "probe-root"
        root_file.write_text("not a directory", encoding="utf-8")
        events = self.temp / "events.jsonl"
        env = {
            **self.env,
            "DESCRIPTION_TRIGGER_PROBE_ROOT": str(root_file),
            "FAKE_OPENCODE_EVENT_LOG": str(events),
        }

        result = self.run_cli("evaluate", self.skill, "--model", "test/model", env=env)

        self.assertEqual(result.returncode, 2)
        self.assertIn("could not create a run directory", result.stderr)
        self.assertFalse(events.exists(), "invalid probe root launched a probe")

    def test_keep_and_standalone_are_documented_options(self) -> None:
        result = self.run_cli("evaluate", "--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--keep", result.stdout)
        self.assertIn("--standalone", result.stdout)

    def test_repeats_and_jobs_default_to_one(self) -> None:
        result = self.run_cli("evaluate", "--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--repeats", result.stdout)
        self.assertIn("--jobs", result.stdout)
        self.assertGreaterEqual(result.stdout.count("(default: 1)"), 2)

    def test_parallel_is_a_documented_option(self) -> None:
        result = self.run_cli("evaluate", "--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--parallel", result.stdout)

    def test_parallel_conflicts_with_jobs_before_launching_opencode(self) -> None:
        result = self.evaluate("--parallel", "--jobs", "2")

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("--parallel", result.stderr)
        self.assertIn("--jobs", result.stderr)
        self.assertIn("not allowed with argument", result.stderr)
        self.assertFalse(self.marker.exists(), "conflicting flags launched OpenCode")
        self.assertEqual(self.probe_directories(), [])

    def test_non_positive_repeats_is_rejected_before_launching_opencode(self) -> None:
        for value in ("0", "-1"):
            with self.subTest(value=value):
                self.marker.unlink(missing_ok=True)

                result = self.evaluate("--repeats", value)

                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("--repeats", result.stderr)
                self.assertIn("greater than zero", result.stderr)
                self.assertFalse(
                    self.marker.exists(), "invalid repeats launched OpenCode"
                )
                self.assertEqual(self.probe_directories(), [])

    def test_non_integer_repeats_is_rejected(self) -> None:
        result = self.evaluate("--repeats", "many")

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("--repeats", result.stderr)
        self.assertIn("integer", result.stderr)
        self.assertFalse(self.marker.exists(), "invalid repeats launched OpenCode")

    def test_non_positive_jobs_is_rejected_before_launching_opencode(self) -> None:
        for value in ("0", "-1"):
            with self.subTest(value=value):
                self.marker.unlink(missing_ok=True)

                result = self.evaluate("--jobs", value)

                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("--jobs", result.stderr)
                self.assertIn("greater than zero", result.stderr)
                self.assertFalse(self.marker.exists(), "invalid jobs launched OpenCode")
                self.assertEqual(self.probe_directories(), [])

    def test_non_integer_jobs_is_rejected(self) -> None:
        result = self.evaluate("--jobs", "many")

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("--jobs", result.stderr)
        self.assertIn("integer", result.stderr)
        self.assertFalse(self.marker.exists(), "invalid jobs launched OpenCode")


class EvaluatePlanningTest(EvaluateTestCase):
    def load_cases(self) -> CaseSet:
        return load_case_set(self.skill, self.default_cases, require_coverage=False)

    def assert_rejected_before_version_read_and_run_root(
        self,
        *message_parts: str,
        **planning_options: Any,
    ) -> None:
        case_set = self.load_cases()
        with (
            mock.patch("opencode_adapter.read_version") as read_version,
            mock.patch(
                "description_trigger.evaluate.create_run_root"
            ) as create_run_root,
            self.assertRaises(ProbeError) as caught,
        ):
            evaluate_cases(
                self.skill,
                case_set,
                "test/model",
                None,
                **planning_options,
            )

        for part in message_parts:
            self.assertIn(part, str(caught.exception))
        read_version.assert_not_called()
        create_run_root.assert_not_called()

    def test_programmatic_non_positive_repeats_fails_before_opencode_work(self) -> None:
        self.assert_rejected_before_version_read_and_run_root(
            "repeats", "greater than zero", repeats=0
        )

    def test_programmatic_non_positive_jobs_fails_before_opencode_work(self) -> None:
        self.assert_rejected_before_version_read_and_run_root(
            "jobs", "greater than zero", jobs=0
        )

    def test_programmatic_parallel_jobs_conflict_fails_before_opencode_work(
        self,
    ) -> None:
        self.assert_rejected_before_version_read_and_run_root(
            "parallel", "jobs", repeats=2, jobs=2, parallel=True
        )


class EvaluateLayoutTest(EvaluateTestCase):
    def test_run_directory_contains_one_directory_per_case(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertRegex(run_directories[0].name, r"^run-[a-z0-9_]+$")
        self.assertEqual(
            sorted(path.name for path in run_directories[0].iterdir() if path.is_dir()),
            sorted(self.cases),
        )
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertIn(f"Run root: {run_directories[0]} (kept)", result.stdout)
        self.assertNotIn("Probe directory", result.stdout)

    def test_repeat_directories_add_a_numeric_suffix(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--repeats", "2", "--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        expected = [
            name for case_id in self.cases for name in (case_id, f"{case_id}-2")
        ]
        self.assertEqual(
            sorted(path.name for path in run_directories[0].iterdir() if path.is_dir()),
            sorted(expected),
        )

    def test_failing_run_keeps_the_run_directory(self) -> None:
        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertEqual(
            sorted(path.name for path in run_directories[0].iterdir() if path.is_dir()),
            sorted(
                identifier for identifier, case in self.cases.items() if case["expect"]
            ),
        )

    def test_colliding_repeat_directory_names_are_rejected(self) -> None:
        self.cases["direct-request-2"] = self.cases.pop("indirect-request")
        self.write_cases(self.case_file)
        events = self.temp / "events.jsonl"
        self.env["FAKE_OPENCODE_EVENT_LOG"] = str(events)

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 2)
        self.assertIn(
            "generated directory names collide: direct-request-2; "
            "rename case IDs so no ID is another ID plus a repeat suffix",
            result.stderr,
        )
        self.assertFalse(events.exists(), "collided probe names launched OpenCode")
        self.assertFalse(
            self.marker.exists(), "collided probe names read OpenCode version"
        )
        self.assertEqual(self.run_directories(), [])


class EvaluateResultTest(EvaluateTestCase):
    def test_completed_target_skill_call_passes(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS direct-request", result.stdout)
        self.assertIn("expected=true", result.stdout)
        self.assertIn("actual=true", result.stdout)
        self.assertRegex(result.stdout, r"duration=\d+\.\d{2}s")
        self.assertIn("Passed: 6", result.stdout)
        self.assertIn("Failed: 0", result.stdout)
        self.assertIn("Error: 0", result.stdout)

    def test_clean_run_without_target_call_fails_positive_cases(self) -> None:
        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("FAIL direct-request", result.stdout)
        self.assertIn("expected=true", result.stdout)
        self.assertIn("actual=false", result.stdout)
        self.assertIn("PASS adjacent-task", result.stdout)
        self.assertIn("Passed: 3", result.stdout)
        self.assertIn("Failed: 3", result.stdout)
        self.assertIn("Error: 0", result.stdout)

    def test_nonzero_exit_without_target_call_is_error(self) -> None:
        self.write_spec(default={"stdout": "", "exit": 1})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("expected=true", result.stdout)
        self.assertIn("actual=ERROR", result.stdout)
        self.assertIn("Error: 6", result.stdout)

    def test_target_error_status_is_error(self) -> None:
        self.write_spec(
            default={
                "stdout": skill_call_stdout("my-skill", status="error"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("actual=ERROR", result.stdout)
        self.assertIn("Error: target skill call failed: denied", result.stdout)
        self.assertIn("Error: 6", result.stdout)

    def test_running_target_call_without_completion_is_error(self) -> None:
        self.write_spec(
            default={
                "stdout": skill_call_stdout("my-skill", status="running"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn(
            "Error: target skill call did not reach a terminal status",
            result.stdout,
        )

    def test_failed_other_skill_call_is_not_reported_as_loaded(self) -> None:
        self.write_spec(
            default={
                "stdout": skill_call_stdout("another-skill", status="error"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL direct-request", result.stdout)
        self.assertIn("actual=false", result.stdout)
        self.assertIn(
            "Diagnostic: other skill call failed: another-skill", result.stdout
        )
        self.assertNotIn("other skill loaded: another-skill", result.stdout)

    def test_other_skill_call_does_not_change_completed_target_result(self) -> None:
        self.write_spec(
            default={
                "stdout": skill_call_stdout("another-skill")
                + skill_call_stdout("my-skill"),
                "exit": 0,
            }
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("PASS direct-request", result.stdout)
        self.assertIn("FAIL adjacent-task", result.stdout)
        self.assertIn("actual=true", result.stdout)
        self.assertIn("Diagnostic: other skill loaded: another-skill", result.stdout)

    def test_malformed_transcript_is_error(self) -> None:
        self.write_spec(default={"stdout": "{ not json\n", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("Error: transcript contained a malformed line", result.stdout)
        self.assertIn("Error: 6", result.stdout)

    def test_run_level_error_event_alone_is_error(self) -> None:
        error_event = json.dumps(
            {
                "type": "error",
                "timestamp": 2,
                "sessionID": "ses_probe",
                "error": {"type": "unknown", "message": "probe failed"},
            }
        )
        self.write_spec(default={"stdout": error_event + "\n", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("Error: probe failed", result.stdout)
        self.assertIn("Error: 6", result.stdout)

    def test_nonzero_exit_after_completed_target_call_still_triggers(self) -> None:
        self.write_spec(default={"stdout": skill_call_stdout("my-skill"), "exit": 1})

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("PASS direct-request", result.stdout)
        self.assertIn("FAIL adjacent-task", result.stdout)
        self.assertIn("actual=true", result.stdout)
        self.assertIn(
            "Note: OpenCode exited with 1 after the target skill call",
            result.stdout,
        )

    def test_error_takes_precedence_over_failure_in_report_and_exit_code(
        self,
    ) -> None:
        prompts: dict[str, Response] = {}
        for case in self.cases.values():
            # Expected positives error out; expected negatives trigger and fail.
            status = "error" if case["expect"] else "completed"
            prompts[case["prompt"]] = {
                "stdout": skill_call_stdout("my-skill", status=status),
            }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("FAIL adjacent-task", result.stdout)
        self.assertIn("Passed: 0", result.stdout)
        self.assertIn("Failed: 3", result.stdout)
        self.assertIn("Error: 3", result.stdout)


class EvaluateRepeatTest(EvaluateTestCase):
    def test_each_case_and_repeat_gets_a_fresh_project(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--repeats", "2", "--jobs", "2", "--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases) * 2)
        self.assertEqual(len(set(probes)), len(probes))
        prompts = [
            (probe / "fake-prompt.txt").read_text(encoding="utf-8") for probe in probes
        ]
        for case in self.cases.values():
            self.assertEqual(prompts.count(case["prompt"]), 2)
        case_by_prompt = {case["prompt"]: case for case in self.cases.values()}
        agent_names: set[str] = set()
        for probe in probes:
            config = self.probe_config(probe)
            self.assertEqual(len(config["agents"]), 1)
            agent_names.update(config["agents"])
            skills = probe / ".opencode" / "skills"
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            self.assertEqual(
                sorted(path.name for path in skills.iterdir() if path.is_dir()),
                sorted(["my-skill", *case_by_prompt[prompt]["available"]]),
            )
        self.assertEqual(len(agent_names), len(probes))

    def test_stable_repeats_pass_and_report_every_actual(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "PASS direct-request expected=true actual=true,true matched=2/2",
            result.stdout,
        )
        self.assertIn(
            "PASS adjacent-task expected=false actual=false,false matched=2/2",
            result.stdout,
        )
        self.assertIn("Passed: 6", result.stdout)
        self.assertIn("Failed: 0", result.stdout)
        self.assertIn("Error: 0", result.stdout)
        self.assertIn("Cases: 6", result.stdout)
        self.assertIn("Runs: 12", result.stdout)

    def test_mixed_repeats_fail_with_all_actuals(self) -> None:
        self.env["FAKE_OPENCODE_STATE"] = str(self.temp / "state")
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = [
            {"stdout": skill_call_stdout("my-skill")},
            {"stdout": "", "exit": 0},
        ]
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(
            "FAIL direct-request expected=true actual=true,false matched=1/2",
            result.stdout,
        )
        self.assertIn("Passed: 5", result.stdout)
        self.assertIn("Failed: 1", result.stdout)
        self.assertIn("Error: 0", result.stdout)
        self.assertIn("Runs: 12", result.stdout)

    def test_negative_case_over_triggering_on_one_repeat_fails(self) -> None:
        self.env["FAKE_OPENCODE_STATE"] = str(self.temp / "state")
        prompts = self.triggering_prompts()
        prompts[self.cases["adjacent-task"]["prompt"]] = [
            {"stdout": skill_call_stdout("my-skill")},
            {"stdout": "", "exit": 0},
        ]
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(
            "FAIL adjacent-task expected=false actual=true,false matched=1/2",
            result.stdout,
        )
        self.assertIn("Passed: 5", result.stdout)
        self.assertIn("Failed: 1", result.stdout)
        self.assertIn("Error: 0", result.stdout)

    def test_undecidable_repeat_is_error_with_match_count(self) -> None:
        self.env["FAKE_OPENCODE_STATE"] = str(self.temp / "state")
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = [
            {"stdout": skill_call_stdout("my-skill")},
            {"stdout": skill_call_stdout("my-skill", status="error"), "exit": 0},
        ]
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(
            "ERROR direct-request expected=true actual=true,ERROR matched=1/2",
            result.stdout,
        )
        self.assertIn("Run 2: Error: target skill call failed: denied", result.stdout)
        self.assertIn("Passed: 5", result.stdout)
        self.assertIn("Failed: 0", result.stdout)
        self.assertIn("Error: 1", result.stdout)

    def test_undecidable_repeat_outranks_mismatch_in_the_same_case(self) -> None:
        self.env["FAKE_OPENCODE_STATE"] = str(self.temp / "state")
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = [
            {"stdout": "", "exit": 0},
            {"stdout": skill_call_stdout("my-skill", status="error"), "exit": 0},
        ]
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(
            "ERROR direct-request expected=true actual=false,ERROR matched=0/2",
            result.stdout,
        )
        self.assertIn("Passed: 5", result.stdout)
        self.assertIn("Failed: 0", result.stdout)
        self.assertIn("Error: 1", result.stdout)


class EvaluateParallelTest(EvaluateTestCase):
    def probe_spans(self, events: Path) -> list[tuple[float, float]]:
        spans: dict[int, dict[str, float]] = {}
        for line in events.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            spans.setdefault(entry["pid"], {})[entry["event"]] = entry["time"]
        return [
            (span["start"], span["end"])
            for span in spans.values()
            if "start" in span and "end" in span
        ]

    def max_overlap(self, spans: list[tuple[float, float]]) -> int:
        return max(
            (
                sum(1 for start, end in spans if start <= other_start < end)
                for other_start, _ in spans
            ),
            default=0,
        )

    def test_parallel_runs_every_case_and_repeat_at_once(self) -> None:
        self.cases = {
            "direct-request": self.cases["direct-request"],
            "adjacent-task": self.cases["adjacent-task"],
        }
        self.case_file = {
            "competitors": {
                "translate-document": "Translate a document into another language."
            },
            "cases": self.cases,
        }
        self.write_cases(self.case_file)
        prompts: dict[str, Response] = {
            case["prompt"]: {
                "stdout": (skill_call_stdout("my-skill") if case["expect"] else ""),
                "sleep": 0.1,
            }
            for case in self.cases.values()
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
        events = self.temp / "events.jsonl"
        self.env["FAKE_OPENCODE_EVENT_LOG"] = str(events)
        self.env["FAKE_OPENCODE_PEER_DIR"] = str(self.temp / "peers")
        self.env["FAKE_OPENCODE_EXPECT_PEERS"] = "4"

        result = self.evaluate("--repeats", "2", "--parallel")

        self.assertEqual(result.returncode, 0, result.stderr)
        spans = self.probe_spans(events)
        self.assertEqual(len(spans), 4)
        self.assertEqual(self.max_overlap(spans), 4)
        self.assertIn("Runs: 4", result.stdout)

    def test_jobs_bounds_concurrent_probes(self) -> None:
        prompts: dict[str, Response] = {
            case["prompt"]: {
                "stdout": (skill_call_stdout("my-skill") if case["expect"] else ""),
                "sleep": 0.1,
            }
            for case in self.cases.values()
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
        events = self.temp / "events.jsonl"
        self.env["FAKE_OPENCODE_EVENT_LOG"] = str(events)
        self.env["FAKE_OPENCODE_PEER_DIR"] = str(self.temp / "peers")
        self.env["FAKE_OPENCODE_EXPECT_PEERS"] = "2"

        result = self.evaluate("--repeats", "2", "--jobs", "2")

        self.assertEqual(result.returncode, 0, result.stderr)
        spans = self.probe_spans(events)
        self.assertEqual(len(spans), len(self.cases) * 2)
        self.assertEqual(self.max_overlap(spans), 2)
        self.assertIn("Runs: 12", result.stdout)

    def test_default_jobs_runs_one_probe_at_a_time(self) -> None:
        prompts: dict[str, Response] = {
            case["prompt"]: {
                "stdout": (skill_call_stdout("my-skill") if case["expect"] else ""),
                "sleep": 0.1,
            }
            for case in self.cases.values()
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
        events = self.temp / "events.jsonl"
        self.env["FAKE_OPENCODE_EVENT_LOG"] = str(events)

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        spans = self.probe_spans(events)
        self.assertEqual(len(spans), len(self.cases))
        self.assertEqual(self.max_overlap(spans), 1)
        self.assertIn("Runs: 6", result.stdout)


class EvaluateProbeTest(EvaluateTestCase):
    def test_each_case_gets_a_fresh_project_with_target_and_selected_competitors(
        self,
    ) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases))
        self.assertEqual(len(set(probes)), len(probes))
        case_by_prompt = {case["prompt"]: case for case in self.cases.values()}
        agent_names = set()
        for probe in probes:
            config = self.probe_config(probe)
            self.assertEqual(len(config["agents"]), 1)
            agent_name, definition = next(iter(config["agents"].items()))
            agent_names.add(agent_name)
            self.assertEqual(definition["mode"], "all")
            skills = probe / ".opencode" / "skills"
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            self.assertEqual(
                sorted(path.name for path in skills.iterdir() if path.is_dir()),
                sorted(["my-skill", *case_by_prompt[prompt]["available"]]),
            )
            self.assertEqual(
                (skills / "my-skill" / "SKILL.md").read_text(encoding="utf-8"),
                (self.skill / "SKILL.md").read_text(encoding="utf-8"),
            )
        self.assertEqual(len(agent_names), len(probes))

    def test_probe_command_uses_json_agent_model_archived_and_stdin(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        for probe in self.probe_directories():
            invocation = json.loads(
                (probe / "fake-opencode.json").read_text(encoding="utf-8")
            )
            agent_name = next(iter(self.probe_config(probe)["agents"]))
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
            self.assertEqual(invocation["cwd"], str(probe))
            self.assertEqual(invocation["pwd"], str(probe))
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            self.assertIn(prompt, {case["prompt"] for case in self.cases.values()})

    def test_keep_probe_directories_keep_config_transcript_and_stderr(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases))
        run_directory = probes[0].parent
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertIn(f"Run root: {run_directory} (kept)", result.stdout)
        self.assertNotIn("Transcript:", result.stdout)
        self.assertNotIn("Stderr:", result.stdout)
        for probe in probes:
            self.assertTrue((probe / ".opencode" / "opencode.json").is_file())
            self.assertTrue((probe / "transcript.jsonl").is_file())
            self.assertTrue((probe / "stderr.txt").is_file())

    def test_standalone_is_passed_through_to_opencode(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep", "--standalone")

        self.assertEqual(result.returncode, 0, result.stderr)
        for probe in self.probe_directories():
            invocation = json.loads(
                (probe / "fake-opencode.json").read_text(encoding="utf-8")
            )
            self.assertEqual(invocation["arguments"][-1], "--standalone")
            self.assertIn("--archived", invocation["arguments"])

    def test_error_probe_directories_keep_transcript_and_stderr(self) -> None:
        self.write_spec(default={"stdout": "", "stderr": "probe failed\n", "exit": 1})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases))
        run_directory = probes[0].parent
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertIn(f"Run root: {run_directory} (kept)", result.stdout)
        self.assertNotIn("Transcript:", result.stdout)
        self.assertNotIn("Stderr:", result.stdout)
        for probe in probes:
            self.assertTrue((probe / ".opencode" / "opencode.json").is_file())
            self.assertTrue((probe / "transcript.jsonl").is_file())
            self.assertEqual(
                (probe / "stderr.txt").read_text(encoding="utf-8"),
                "probe failed\n",
            )

    def test_staging_rejection_becomes_a_case_error_and_retains_probe(self) -> None:
        external = self.temp / "outside"
        external.mkdir()
        (self.skill / "references").symlink_to(external)

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn(
            "Error: skill runtime resource must not be a symlink: "
            f"{self.skill / 'references'}",
            result.stdout,
        )
        self.assertIn("Error: 6", result.stdout)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases))
        run_directory = probes[0].parent
        self.assertIn(f"Run root: {run_directory} (kept)", result.stdout)
        self.assertNotIn("Warning:", result.stdout)
        for probe in probes:
            self.assertTrue(
                (probe / ".opencode" / "skills" / "my-skill" / "SKILL.md").is_file()
            )

    def test_adapter_prepare_failure_becomes_a_case_error(self) -> None:
        with mock.patch(
            "opencode_adapter.prepare_role",
            side_effect=OpenCodeError(
                "could not write OpenCode role configuration in probe: blocked"
            ),
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn(
            "Error: could not write OpenCode role configuration in probe: blocked",
            result.stdout,
        )
        self.assertIn("Error: 6", result.stdout)

    def test_adapter_run_failure_becomes_a_case_error(self) -> None:
        with mock.patch(
            "opencode_adapter.run_role",
            side_effect=OpenCodeError("could not run OpenCode in probe: blocked"),
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn(
            "Error: could not run OpenCode in probe: blocked",
            result.stdout,
        )
        self.assertIn("Error: 6", result.stdout)

    def test_report_records_run_metadata(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cases: 6", result.stdout)
        self.assertIn("Runs: 6", result.stdout)
        self.assertRegex(result.stdout, r"Total duration: \d+\.\d{2}s")
        self.assertIn("Skill: my-skill", result.stdout)
        self.assertIn(f"Case path: {self.default_cases}", result.stdout)
        self.assertRegex(result.stdout, r"Run root: .+ \(deleted\)")
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertNotIn("Probe directory", result.stdout)
        self.assertIn("Model: test/model", result.stdout)
        self.assertIn("OpenCode version: fake-opencode 9.9.9", result.stdout)


class EvaluateCleanupTest(EvaluateTestCase):
    def test_passing_probe_directories_are_deleted_by_default(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.probe_directories(), [])
        self.assertEqual(self.run_directories(), [])
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertRegex(
            result.stdout,
            rf"Run root: {self.tmp}/run-\S+ \(deleted\)",
        )
        self.assertNotIn("Probe directory", result.stdout)
        self.assertNotIn("Warning:", result.stdout)
        self.assertNotIn("Transcript:", result.stdout)
        self.assertNotIn("Stderr:", result.stdout)

    def test_failing_probe_directories_are_retained_with_output(self) -> None:
        self.write_spec(default={"stdout": "", "stderr": "probe note\n", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout)
        failing_prompts = {
            case["prompt"] for case in self.cases.values() if case["expect"]
        }
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(failing_prompts))
        run_directory = probes[0].parent
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertIn(f"Run root: {run_directory} (kept)", result.stdout)
        self.assertNotIn("Warning:", result.stdout)
        self.assertNotIn("Transcript:", result.stdout)
        self.assertNotIn("Stderr:", result.stdout)
        for probe in probes:
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            self.assertIn(prompt, failing_prompts)
            self.assertTrue((probe / "transcript.jsonl").is_file())
            self.assertEqual(
                (probe / "stderr.txt").read_text(encoding="utf-8"),
                "probe note\n",
            )

    def test_failing_case_retains_every_repeat_directory(self) -> None:
        self.env["FAKE_OPENCODE_STATE"] = str(self.temp / "state")
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = [
            {"stdout": skill_call_stdout("my-skill")},
            {"stdout": "", "exit": 0},
        ]
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate("--repeats", "2")

        self.assertEqual(result.returncode, 1, result.stdout)
        probes = self.probe_directories()
        self.assertEqual(len(probes), 2)
        self.assertEqual(result.stdout.count("Run root:"), 1)
        self.assertIn(f"Run root: {probes[0].parent} (kept)", result.stdout)
        self.assertNotIn("Warning:", result.stdout)
        for probe in probes:
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            self.assertEqual(prompt, self.cases["direct-request"]["prompt"])
            self.assertTrue((probe / "transcript.jsonl").is_file())
            self.assertTrue((probe / "stderr.txt").is_file())

    def test_keep_reports_the_run_root_as_kept_without_a_warning(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertIn(f"Run root: {run_directories[0]} (kept)", result.stdout)
        self.assertNotIn("Warning:", result.stdout)
        self.assertNotIn("Warning:", result.stderr)

    def test_errored_cases_keep_the_run_root_without_a_warning(self) -> None:
        self.write_spec(default={"stdout": "", "stderr": "probe failed\n", "exit": 1})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout)
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertIn(f"Run root: {run_directories[0]} (kept)", result.stdout)
        self.assertNotIn("Warning:", result.stdout)
        self.assertNotIn("Warning:", result.stderr)

    def test_failed_probe_deletion_keeps_evidence_and_warns_on_stdout(self) -> None:
        self.trigger_expected_cases()

        with mock.patch(
            "description_trigger.evaluate.remove_probe", return_value=False
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases))
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertIn(f"Run root: {run_directories[0]} (kept)", result.stdout)
        self.assertIn("Warning:", result.stdout)
        self.assertIn("could not delete probe directory", result.stdout)
        self.assertNotIn("Warning:", result.stderr)
        self.assertNotIn("warning", result.stderr.lower())

    def test_failed_run_root_deletion_keeps_root_and_warns_on_stdout(self) -> None:
        self.trigger_expected_cases()

        with mock.patch("pathlib.Path.rmdir", side_effect=OSError("blocked")):
            result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.probe_directories(), [])
        run_directories = self.run_directories()
        self.assertEqual(len(run_directories), 1)
        self.assertIn(f"Run root: {run_directories[0]} (kept)", result.stdout)
        self.assertIn("Warning:", result.stdout)
        self.assertIn("could not delete run root", result.stdout)
        self.assertNotIn("Warning:", result.stderr)
        self.assertNotIn("warning", result.stderr.lower())

    def test_report_is_rendered_after_cleanup(self) -> None:
        self.trigger_expected_cases()
        original_format_report = cli_module.format_report
        roots_at_render: list[list[Path]] = []

        def format_report(report: Any) -> str:
            roots_at_render.append(self.run_directories())
            return original_format_report(report)

        with mock.patch(
            "description_trigger.cli.format_report", side_effect=format_report
        ):
            result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(roots_at_render, [[]])
        self.assertRegex(result.stdout, r"Run root: .+ \(deleted\)")

    def test_report_summary_uses_canonical_order_and_terminal_run_root(self) -> None:
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        labels = [
            "  Passed:",
            "  Failed:",
            "  Error:",
            "  Cases:",
            "  Runs:",
            "  Total duration:",
            "  Skill:",
            "  Case path:",
            "  Model:",
            "  OpenCode version:",
            "  Run root:",
        ]
        positions = [result.stdout.index(label) for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("Probe directory", result.stdout)
        self.assertEqual(result.stdout.count("Run root:"), 1)
        last_line = result.stdout.rstrip("\n").splitlines()[-1]
        self.assertTrue(last_line.startswith("  Run root: "))
        self.assertTrue(last_line.endswith(" (kept)"))


class EvaluateTimeoutTest(EvaluateTestCase):
    def hang(
        self,
        prompt: str,
        *,
        stdout: str = "",
        ignore_sigterm: bool = False,
    ) -> None:
        self.write_spec(
            prompts={
                prompt: {
                    "stdout": stdout,
                    "sleep": 60,
                    "ignore_sigterm": ignore_sigterm,
                }
            },
            default={"stdout": "", "exit": 0},
        )

    def timed_probe(self, case_id: str) -> Path:
        prompt = self.cases[case_id]["prompt"]
        probes = [
            probe
            for probe in self.probe_directories()
            if (probe / "fake-prompt.txt").read_text(encoding="utf-8") == prompt
        ]
        self.assertEqual(len(probes), 1)
        return probes[0]

    def assert_process_stopped(self, probe: Path) -> None:
        invocation = json.loads(
            (probe / "fake-opencode.json").read_text(encoding="utf-8")
        )
        with self.assertRaises(ProcessLookupError):
            os.kill(invocation["pid"], 0)

    def test_timeout_option_defaults_to_no_timeout(self) -> None:
        result = self.run_cli("evaluate", "--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--timeout", result.stdout)
        self.assertIn("default: None)", result.stdout)

    def test_non_positive_timeout_is_rejected(self) -> None:
        result = self.evaluate("--timeout", "0")

        self.assertEqual(result.returncode, 2)
        self.assertIn("timeout must be greater than zero", result.stderr)
        self.assertFalse(self.marker.exists(), "invalid timeout launched OpenCode")

    def test_non_finite_timeout_is_rejected(self) -> None:
        for value in ("nan", "inf"):
            with self.subTest(value=value):
                result = self.evaluate("--timeout", value)

                self.assertEqual(result.returncode, 2)
                self.assertIn("timeout must be finite", result.stderr)
                self.assertFalse(
                    self.marker.exists(), "invalid timeout launched OpenCode"
                )

    def test_timeout_before_target_call_is_error(self) -> None:
        self.hang(self.cases["direct-request"]["prompt"])

        started = time.monotonic()
        result = self.evaluate("--timeout", str(TEST_TIMEOUT))
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 10)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertIn("expected=true", result.stdout)
        self.assertIn("actual=ERROR", result.stdout)
        self.assertIn(
            "Error: OpenCode timed out before loading my-skill", result.stdout
        )
        self.assertIn(
            f"Diagnostic: probe timed out after {TEST_TIMEOUT}s; sent SIGTERM",
            result.stdout,
        )
        probe = self.timed_probe("direct-request")
        self.assertTrue((probe / "transcript.jsonl").is_file())
        self.assert_process_stopped(probe)

    def test_timeout_after_completed_target_call_triggers_with_note(self) -> None:
        self.hang(
            self.cases["direct-request"]["prompt"],
            stdout=skill_call_stdout("my-skill"),
        )

        started = time.monotonic()
        result = self.evaluate("--timeout", str(TEST_TIMEOUT), "--keep")
        elapsed = time.monotonic() - started

        self.assertLess(elapsed, 10)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("PASS direct-request", result.stdout)
        self.assertIn("expected=true", result.stdout)
        self.assertIn("actual=true", result.stdout)
        self.assertIn(
            "Note: OpenCode timed out after the target skill call", result.stdout
        )
        self.assertIn(
            f"Diagnostic: probe timed out after {TEST_TIMEOUT}s; sent SIGTERM",
            result.stdout,
        )
        probe = self.timed_probe("direct-request")
        self.assertTrue((probe / "transcript.jsonl").is_file())
        self.assert_process_stopped(probe)

    def test_hung_probe_gets_sigkill_after_grace_period(self) -> None:
        marker = self.temp / "sigterm-received"
        self.env["FAKE_OPENCODE_SIGTERM_MARKER"] = str(marker)
        self.hang(self.cases["direct-request"]["prompt"], ignore_sigterm=True)

        started = time.monotonic()
        result = self.evaluate("--timeout", str(TEST_TIMEOUT))
        elapsed = time.monotonic() - started

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("ERROR direct-request", result.stdout)
        self.assertTrue(marker.is_file(), "SIGTERM was not delivered")
        self.assertIn(
            f"Diagnostic: probe timed out after {TEST_TIMEOUT}s; "
            "sent SIGTERM, then SIGKILL\n",
            result.stdout,
        )
        self.assertGreaterEqual(elapsed, TEST_TIMEOUT + TEST_GRACE_SECONDS - 0.1)
        self.assertLess(elapsed, 10)
        self.assert_process_stopped(self.timed_probe("direct-request"))


class EvaluateCompetitorProbeTest(EvaluateTestCase):
    def test_probe_contains_target_and_exactly_selected_competitors(self) -> None:
        self.cases["direct-request"]["available"] = [
            "diagnose-build-failure",
            "translate-document",
        ]
        self.write_cases(self.case_file)
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(self.cases))
        case_by_prompt = {case["prompt"]: case for case in self.cases.values()}
        for probe in probes:
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            case = case_by_prompt[prompt]
            skills = probe / ".opencode" / "skills"
            self.assertEqual(
                sorted(path.name for path in skills.iterdir() if path.is_dir()),
                sorted(["my-skill", *case["available"]]),
            )
            self.assertEqual(
                (skills / "my-skill" / "SKILL.md").read_text(encoding="utf-8"),
                (self.skill / "SKILL.md").read_text(encoding="utf-8"),
            )
            for competitor in case["available"]:
                competitor_dir = skills / competitor
                self.assertEqual(
                    sorted(path.name for path in competitor_dir.iterdir()),
                    ["SKILL.md"],
                )
            for competitor in self.case_file["competitors"]:
                if competitor not in case["available"]:
                    self.assertFalse(
                        (skills / competitor).exists(),
                        f"unselected competitor {competitor} staged",
                    )

    def test_generated_competitor_manifests_are_sparse_declared_and_neutral(
        self,
    ) -> None:
        description = 'Translate: "quoted" documents.\nKeep the layout.'
        self.case_file["competitors"]["translate-document"] = description
        self.cases["direct-request"]["available"] = [
            "diagnose-build-failure",
            "translate-document",
        ]
        self.write_cases(self.case_file)
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        case_by_prompt = {case["prompt"]: case for case in self.cases.values()}
        for probe in self.probe_directories():
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            case = case_by_prompt[prompt]
            for name in case["available"]:
                manifest = (
                    probe / ".opencode" / "skills" / name / "SKILL.md"
                ).read_text(encoding="utf-8")
                lines = manifest.splitlines()
                self.assertEqual(lines[0], "---")
                closing = lines.index("---", 1)
                frontmatter = lines[1:closing]
                self.assertEqual(
                    [line.split(":", 1)[0] for line in frontmatter],
                    ["name", "description"],
                )
                self.assertEqual(frontmatter[0], f"name: {name}")
                declared = self.case_file["competitors"][name]
                encoded = frontmatter[1].split(": ", 1)[1]
                self.assertEqual(json.loads(encoded), declared)
                body = "\n".join(lines[closing + 1 :]).strip()
                self.assertTrue(body, "competitor body is empty")
                lowered = body.lower()
                for forbidden in (
                    "evaluation",
                    "placeholder",
                    "my-skill",
                    "translate-document",
                    "diagnose-build-failure",
                ):
                    self.assertNotIn(forbidden, lowered)

    def test_probe_permissions_allow_target_and_advertised_competitors_only(
        self,
    ) -> None:
        self.cases["direct-request"]["available"] = [
            "diagnose-build-failure",
            "translate-document",
        ]
        self.write_cases(self.case_file)
        self.trigger_expected_cases()

        result = self.evaluate("--keep")

        self.assertEqual(result.returncode, 0, result.stderr)
        case_by_prompt = {case["prompt"]: case for case in self.cases.values()}
        for probe in self.probe_directories():
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            case = case_by_prompt[prompt]
            config = self.probe_config(probe)
            definition = next(iter(config["agents"].values()))
            permissions = definition["permissions"]
            self.assertEqual(
                permissions[0],
                {"action": "*", "resource": "*", "effect": "deny"},
            )
            self.assertTrue(
                all(rule["action"] == "skill" for rule in permissions[1:]),
                permissions,
            )
            allowed = sorted(
                (rule["action"], rule["resource"])
                for rule in permissions
                if rule["effect"] == "allow"
            )
            self.assertEqual(
                allowed,
                sorted(
                    [
                        ("skill", "my-skill"),
                        *(("skill", name) for name in case["available"]),
                    ]
                ),
            )


class EvaluateCompetitorVerdictTest(EvaluateTestCase):
    def test_negative_passes_when_only_a_competitor_loads(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["adjacent-task"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            "PASS adjacent-task expected=false actual=false",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill loaded: translate-document",
            result.stdout,
        )

    def test_negative_fails_when_competitor_and_target_load(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["adjacent-task"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document")
            + skill_call_stdout("my-skill"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            "FAIL adjacent-task expected=false actual=true",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill loaded: translate-document",
            result.stdout,
        )

    def test_positive_fails_when_only_a_competitor_loads(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(
            "FAIL direct-request expected=true actual=false",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill loaded: translate-document",
            result.stdout,
        )

    def test_positive_passes_when_target_and_competitor_load(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document")
            + skill_call_stdout("my-skill"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            "PASS direct-request expected=true actual=true",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill loaded: translate-document",
            result.stdout,
        )


class EvaluateCompetitorDiagnosticsTest(EvaluateTestCase):
    def test_competitor_call_error_is_only_a_diagnostic(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["adjacent-task"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document", status="error"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            "PASS adjacent-task expected=false actual=false",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill call failed: translate-document",
            result.stdout,
        )
        self.assertIn("Error: 0", result.stdout)

    def test_competitor_incomplete_call_does_not_alter_verdict(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document", status="running")
            + skill_call_stdout("my-skill"),
            "exit": 0,
        }
        prompts[self.cases["adjacent-task"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document", status="running"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            "PASS direct-request expected=true actual=true",
            result.stdout,
        )
        self.assertIn(
            "PASS adjacent-task expected=false actual=false",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill call: translate-document (running)",
            result.stdout,
        )
        self.assertIn("Error: 0", result.stdout)

    def test_competitor_timeout_status_is_only_a_diagnostic(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["adjacent-task"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document", status="timeout"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            "PASS adjacent-task expected=false actual=false",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill call: translate-document (timeout)",
            result.stdout,
        )
        self.assertIn("Error: 0", result.stdout)

    def test_target_error_remains_error_when_competitor_completed(self) -> None:
        prompts = self.triggering_prompts()
        prompts[self.cases["direct-request"]["prompt"]] = {
            "stdout": skill_call_stdout("translate-document")
            + skill_call_stdout("my-skill", status="error"),
            "exit": 0,
        }
        self.write_spec(prompts=prompts, default={"stdout": "", "exit": 0})

        result = self.evaluate()

        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("ERROR direct-request expected=true", result.stdout)
        self.assertIn(
            "Error: target skill call failed: denied",
            result.stdout,
        )
        self.assertIn(
            "Diagnostic: other skill loaded: translate-document",
            result.stdout,
        )


class EvaluateCompetitorReportTest(EvaluateTestCase):
    def test_every_case_line_reports_available_competitors_in_stable_order(
        self,
    ) -> None:
        self.cases["direct-request"]["available"] = [
            "translate-document",
            "diagnose-build-failure",
        ]
        self.write_cases(self.case_file)
        self.trigger_expected_cases()

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        case_lines = {
            line.split()[1]: line
            for line in result.stdout.splitlines()
            if line.startswith(("PASS ", "FAIL ", "ERROR "))
        }
        self.assertEqual(sorted(case_lines), sorted(self.cases))
        self.assertIn(
            "available=diagnose-build-failure,translate-document",
            case_lines["direct-request"],
        )
        self.assertIn(
            "available=diagnose-build-failure",
            case_lines["out-of-scope-keyword"],
        )
        for case_id in self.cases:
            self.assertIn("available=", case_lines[case_id])


class EvaluateCompetitorCleanupTest(EvaluateTestCase):
    def test_failed_probes_retain_generated_competitor_skills(self) -> None:
        result = self.evaluate()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        positive_cases = {
            case["prompt"]: case for case in self.cases.values() if case["expect"]
        }
        probes = self.probe_directories()
        self.assertEqual(len(probes), len(positive_cases))
        for probe in probes:
            prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
            case = positive_cases[prompt]
            skills = probe / ".opencode" / "skills"
            self.assertEqual(
                sorted(path.name for path in skills.iterdir() if path.is_dir()),
                sorted(["my-skill", *case["available"]]),
            )
            for name in case["available"]:
                manifest = (skills / name / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn(f"name: {name}", manifest)
                self.assertEqual(
                    json.loads(manifest.splitlines()[2].split(": ", 1)[1]),
                    self.case_file["competitors"][name],
                )


class EvaluateSmokeTest(EvaluateTestCase):
    def verify_probe_response(self, case: dict[str, Any]) -> dict[str, Any]:
        return {
            "verify_probe": True,
            "target": "my-skill",
            "expected_skills": ["my-skill", *case["available"]],
        }

    def test_synthetic_probe_loads_target_skill_under_deny_all(self) -> None:
        self.write_spec(
            prompts={
                case["prompt"]: self.verify_probe_response(case)
                for case in self.cases.values()
                if case["expect"]
            },
            default={"stdout": "", "exit": 0},
        )

        result = self.evaluate()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS direct-request", result.stdout)
        self.assertIn("Passed: 6", result.stdout)

    def test_synthetic_fixture_reports_pass_fail_and_error_exit_codes(self) -> None:
        self.assertEqual(len(self.cases), 6)
        self.assertEqual(
            sum(case["expect"] for case in self.cases.values()),
            3,
        )

        # PASS: every positive verifies the deny-all probe and loads the target
        # skill; every negative finishes cleanly without a target call.
        self.write_spec(
            prompts={
                case["prompt"]: self.verify_probe_response(case)
                for case in self.cases.values()
                if case["expect"]
            },
            default={"stdout": "", "exit": 0},
        )
        passed = self.evaluate("--jobs", "2")

        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("PASS direct-request expected=true actual=true", passed.stdout)
        self.assertIn("PASS adjacent-task expected=false actual=false", passed.stdout)
        self.assertIn("Passed: 6", passed.stdout)
        self.assertIn("Failed: 0", passed.stdout)
        self.assertIn("Error: 0", passed.stdout)

        # FAIL: no prompt triggers, so every positive under-triggers while
        # every negative still passes.
        self.write_spec(default={"stdout": "", "exit": 0})
        failed = self.evaluate("--jobs", "2")

        self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
        self.assertIn("FAIL direct-request expected=true actual=false", failed.stdout)
        self.assertIn("PASS adjacent-task expected=false actual=false", failed.stdout)
        self.assertIn("Passed: 3", failed.stdout)
        self.assertIn("Failed: 3", failed.stdout)
        self.assertIn("Error: 0", failed.stdout)

        # ERROR: OpenCode exits non-zero before any target call, so every case
        # is undecided and ERROR outranks FAIL.
        self.write_spec(default={"stdout": "", "stderr": "probe failed\n", "exit": 1})
        errored = self.evaluate("--jobs", "2")

        self.assertEqual(errored.returncode, 2, errored.stdout + errored.stderr)
        self.assertIn("ERROR direct-request expected=true actual=ERROR", errored.stdout)
        self.assertIn("ERROR adjacent-task expected=false actual=ERROR", errored.stdout)
        self.assertIn("Passed: 0", errored.stdout)
        self.assertIn("Failed: 0", errored.stdout)
        self.assertIn("Error: 6", errored.stdout)
