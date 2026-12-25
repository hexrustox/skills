"""Tests for the evaluate command, driven through the CLI."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from description_trigger import cli as cli_module
from description_trigger.cases import CaseSet, load_case_set
from description_trigger.evaluate import evaluate_cases
from description_trigger.probe import ProbeError
from opencode_adapter import OpenCodeError

Response = dict[str, Any] | list[dict[str, Any]]

TEST_TIMEOUT = 0.2
TEST_GRACE_SECONDS = 1.0


def load_cases(skill: Path, default_cases: Path) -> CaseSet:
    return load_case_set(skill, default_cases, require_coverage=False)


def assert_rejected_before_version_read_and_run_root(
    skill: Path,
    default_cases: Path,
    *message_parts: str,
    **planning_options: Any,
) -> None:
    case_set = load_cases(skill, default_cases)
    with (
        mock.patch("opencode_adapter.read_version") as read_version,
        mock.patch("description_trigger.evaluate.create_run_root") as create_run_root,
        pytest.raises(ProbeError) as caught,
    ):
        evaluate_cases(
            skill,
            case_set,
            "test/model",
            None,
            **planning_options,
        )

    for part in message_parts:
        assert part in str(caught.value)
    read_version.assert_not_called()
    create_run_root.assert_not_called()


def probe_spans(events: Path) -> list[tuple[float, float]]:
    spans: dict[int, dict[str, float]] = {}
    for line in events.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        spans.setdefault(entry["pid"], {})[entry["event"]] = entry["time"]
    return [
        (span["start"], span["end"])
        for span in spans.values()
        if "start" in span and "end" in span
    ]


def max_overlap(spans: list[tuple[float, float]]) -> int:
    return max(
        (
            sum(1 for start, end in spans if start <= other_start < end)
            for other_start, _ in spans
        ),
        default=0,
    )


def hang(
    write_spec: Callable[..., Path],
    cases: dict[str, Any],
    prompt: str,
    *,
    stdout: str = "",
    ignore_sigterm: bool = False,
) -> None:
    write_spec(
        prompts={
            prompt: {
                "stdout": stdout,
                "sleep": 60,
                "ignore_sigterm": ignore_sigterm,
            }
        },
        default={"stdout": "", "exit": 0},
    )


def timed_probe(
    probe_directories: Callable[[], list[Path]],
    cases: dict[str, Any],
    case_id: str,
) -> Path:
    prompt = cases[case_id]["prompt"]
    probes = [
        probe
        for probe in probe_directories()
        if (probe / "fake-prompt.txt").read_text(encoding="utf-8") == prompt
    ]
    assert len(probes) == 1
    return probes[0]


def assert_process_stopped(probe: Path) -> None:
    invocation = json.loads((probe / "fake-opencode.json").read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(invocation["pid"], 0)


def verify_probe_response(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "verify_probe": True,
        "target": "my-skill",
        "expected_skills": ["my-skill", *case["available"]],
    }


def test_model_is_required(
    skill: Path,
    marker_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = run_cli("evaluate", skill)
    assert result.returncode == 2
    assert "--model" in result.stderr
    assert not marker_path.exists(), "missing model launched OpenCode"


def test_invalid_case_file_exits_2_without_launching_opencode(
    marker_path: Path,
    write_cases: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_cases("{ not json")
    result = evaluate()
    assert result.returncode == 2
    assert "invalid JSON" in result.stderr
    assert not marker_path.exists(), "preflight launched OpenCode"
    assert probe_directories() == []


def test_skill_without_manifest_is_evaluated_as_probe_errors(
    skill: Path,
    cases: dict[str, Any],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    (skill / "SKILL.md").unlink()
    result = evaluate()
    assert result.returncode == 2, result.stdout + result.stderr
    assert "ERROR direct-request" in result.stdout
    assert "Error: 6" in result.stdout
    assert result.stderr == ""
    assert len(probe_directories()) == len(cases)


def test_hidden_skill_is_evaluated(
    marker_path: Path,
    write_skill: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_skill(
        frontmatter="name: my-skill\ndescription: Summarize documents and pull out the key points.\ndisable-model-invocation: true"
    )
    trigger_expected_cases()
    result = evaluate()
    assert result.returncode == 0, result.stderr
    assert marker_path.exists(), "evaluation skipped the probes"


def test_case_file_below_coverage_minimum_is_evaluated(
    case_file: dict[str, Any],
    cases: dict[str, Any],
    write_cases: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    _new_cases = {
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
    cases.clear()
    cases.update(_new_cases)
    _new_case_file = {
        "competitors": {
            "translate-document": "Translate a document into another language."
        },
        "cases": cases,
    }
    case_file.clear()
    case_file.update(_new_case_file)
    write_cases(case_file)
    trigger_expected_cases()
    result = evaluate()
    assert result.returncode == 0, result.stderr
    assert "Cases: 2" in result.stdout


def test_empty_case_file_exits_2_without_launching_opencode(
    marker_path: Path,
    write_cases: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_cases(
        {
            "competitors": {
                "translate-document": "Translate a document into another language."
            },
            "cases": {},
        }
    )
    result = evaluate()
    assert result.returncode == 2
    assert "no cases" in result.stderr
    assert not marker_path.exists(), "preflight launched OpenCode"
    assert probe_directories() == []


def test_invalid_case_schema_exits_2_without_launching_opencode(
    marker_path: Path,
    case_file: dict[str, Any],
    cases: dict[str, Any],
    write_cases: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases["direct-request"]["expect"] = "true"
    write_cases(case_file)
    result = evaluate()
    assert result.returncode == 2
    assert "must be a JSON boolean" in result.stderr
    assert not marker_path.exists(), "preflight launched OpenCode"
    assert probe_directories() == []


def test_missing_skill_directory_exits_2_without_launching_opencode(
    tmp_path: Path,
    skill: Path,
    marker_path: Path,
    case_file: dict[str, Any],
    write_cases: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases = write_cases(case_file, tmp_path / "outside" / "cases.json")
    skill.rename(tmp_path / "gone")
    result = evaluate("--cases", cases)
    assert result.returncode == 2
    assert "skill directory not found" in result.stderr
    assert not marker_path.exists(), "preflight launched OpenCode"
    assert probe_directories() == []


def test_explicit_case_path_is_used(
    tmp_path: Path,
    case_file: dict[str, Any],
    write_cases: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases = write_cases(case_file, tmp_path / "outside" / "cases.json")
    trigger_expected_cases()
    result = evaluate("--cases", cases)
    assert result.returncode == 0, result.stderr
    assert f"Case path: {cases}" in result.stdout


def test_unusable_probe_root_exits_2_without_launching_a_probe(
    tmp_path: Path,
    skill: Path,
    written_cases: Path,
    opencode_env: dict[str, str],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    root_file = tmp_path / "probe-root"
    root_file.write_text("not a directory", encoding="utf-8")
    events = tmp_path / "events.jsonl"
    env = {
        **opencode_env,
        "DESCRIPTION_TRIGGER_PROBE_ROOT": str(root_file),
        "FAKE_OPENCODE_EVENT_LOG": str(events),
    }
    result = run_cli("evaluate", skill, "--model", "test/model", env=env)
    assert result.returncode == 2
    assert "could not create a run directory" in result.stderr
    assert not events.exists(), "invalid probe root launched a probe"


def test_keep_and_standalone_are_documented_options(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = run_cli("evaluate", "--help")
    assert result.returncode == 0, result.stderr
    assert "--keep" in result.stdout
    assert "--standalone" in result.stdout


def test_repeats_and_jobs_default_to_one(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = run_cli("evaluate", "--help")
    assert result.returncode == 0, result.stderr
    assert "--repeats" in result.stdout
    assert "--jobs" in result.stdout
    assert result.stdout.count("(default: 1)") >= 2


def test_parallel_is_a_documented_option(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = run_cli("evaluate", "--help")
    assert result.returncode == 0, result.stderr
    assert "--parallel" in result.stdout


def test_parallel_conflicts_with_jobs_before_launching_opencode(
    marker_path: Path,
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = evaluate("--parallel", "--jobs", "2")
    assert result.returncode == 2, result.stdout
    assert "--parallel" in result.stderr
    assert "--jobs" in result.stderr
    assert "not allowed with argument" in result.stderr
    assert not marker_path.exists(), "conflicting flags launched OpenCode"
    assert probe_directories() == []


@pytest.mark.parametrize("value", ["0", "-1"], ids=["value=0", "value=-1"])
def test_non_positive_repeats_is_rejected_before_launching_opencode(
    value: str,
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
    marker_path: Path,
    probe_directories: Callable[[], list[Path]],
) -> None:
    result = evaluate("--repeats", value)

    assert result.returncode == 2, result.stdout
    assert "--repeats" in result.stderr
    assert "greater than zero" in result.stderr
    assert not marker_path.exists(), "invalid repeats launched OpenCode"
    assert probe_directories() == []


def test_non_integer_repeats_is_rejected(
    marker_path: Path, evaluate: Callable[..., subprocess.CompletedProcess[str]]
) -> None:
    result = evaluate("--repeats", "many")
    assert result.returncode == 2, result.stdout
    assert "--repeats" in result.stderr
    assert "integer" in result.stderr
    assert not marker_path.exists(), "invalid repeats launched OpenCode"


@pytest.mark.parametrize("value", ["0", "-1"], ids=["value=0", "value=-1"])
def test_non_positive_jobs_is_rejected_before_launching_opencode(
    value: str,
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
    marker_path: Path,
    probe_directories: Callable[[], list[Path]],
) -> None:
    result = evaluate("--jobs", value)

    assert result.returncode == 2, result.stdout
    assert "--jobs" in result.stderr
    assert "greater than zero" in result.stderr
    assert not marker_path.exists(), "invalid jobs launched OpenCode"
    assert probe_directories() == []


def test_non_integer_jobs_is_rejected(
    marker_path: Path, evaluate: Callable[..., subprocess.CompletedProcess[str]]
) -> None:
    result = evaluate("--jobs", "many")
    assert result.returncode == 2, result.stdout
    assert "--jobs" in result.stderr
    assert "integer" in result.stderr
    assert not marker_path.exists(), "invalid jobs launched OpenCode"


def test_programmatic_non_positive_repeats_fails_before_opencode_work(
    skill: Path, written_cases: Path
) -> None:
    assert_rejected_before_version_read_and_run_root(
        skill, written_cases, "repeats", "greater than zero", repeats=0
    )


def test_programmatic_non_positive_jobs_fails_before_opencode_work(
    skill: Path, written_cases: Path
) -> None:
    assert_rejected_before_version_read_and_run_root(
        skill, written_cases, "jobs", "greater than zero", jobs=0
    )


def test_programmatic_parallel_jobs_conflict_fails_before_opencode_work(
    skill: Path, written_cases: Path
) -> None:
    assert_rejected_before_version_read_and_run_root(
        skill, written_cases, "parallel", "jobs", repeats=2, jobs=2, parallel=True
    )


def test_run_directory_contains_one_directory_per_case(
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    assert re.search("^run-[a-z0-9_]+$", run_directories[0].name)
    assert sorted(
        path.name for path in run_directories[0].iterdir() if path.is_dir()
    ) == sorted(cases)
    assert result.stdout.count("Run root:") == 1
    assert f"Run root: {run_directories[0]} (kept)" in result.stdout
    assert "Probe directory" not in result.stdout


def test_repeat_directories_add_a_numeric_suffix(
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--repeats", "2", "--keep")
    assert result.returncode == 0, result.stderr
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    expected = [name for case_id in cases for name in (case_id, f"{case_id}-2")]
    assert sorted(
        path.name for path in run_directories[0].iterdir() if path.is_dir()
    ) == sorted(expected)


def test_failing_run_keeps_the_run_directory(
    cases: dict[str, Any],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = evaluate()
    assert result.returncode == 1, result.stdout
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    assert sorted(
        path.name for path in run_directories[0].iterdir() if path.is_dir()
    ) == sorted((identifier for identifier, case in cases.items() if case["expect"]))


def test_colliding_repeat_directory_names_are_rejected(
    tmp_path: Path,
    marker_path: Path,
    case_file: dict[str, Any],
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_cases: Callable[..., Path],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases["direct-request-2"] = cases.pop("indirect-request")
    write_cases(case_file)
    events = tmp_path / "events.jsonl"
    opencode_env["FAKE_OPENCODE_EVENT_LOG"] = str(events)
    result = evaluate("--repeats", "2")
    assert result.returncode == 2
    assert (
        "generated directory names collide: direct-request-2; rename case IDs so no ID is another ID plus a repeat suffix"
        in result.stderr
    )
    assert not events.exists(), "collided probe names launched OpenCode"
    assert not marker_path.exists(), "collided probe names read OpenCode version"
    assert get_run_directories() == []


def test_completed_target_skill_call_passes(
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate()
    assert result.returncode == 0, result.stderr
    assert "PASS direct-request" in result.stdout
    assert "expected=true" in result.stdout
    assert "actual=true" in result.stdout
    assert re.search("duration=\\d+\\.\\d{2}s", result.stdout)
    assert "Passed: 6" in result.stdout
    assert "Failed: 0" in result.stdout
    assert "Error: 0" in result.stdout


def test_clean_run_without_target_call_fails_positive_cases(
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = evaluate()
    assert result.returncode == 1, result.stderr
    assert "FAIL direct-request" in result.stdout
    assert "expected=true" in result.stdout
    assert "actual=false" in result.stdout
    assert "PASS adjacent-task" in result.stdout
    assert "Passed: 3" in result.stdout
    assert "Failed: 3" in result.stdout
    assert "Error: 0" in result.stdout


def test_nonzero_exit_without_target_call_is_error(
    write_spec: Callable[..., Path],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(default={"stdout": "", "exit": 1})
    result = evaluate()
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "expected=true" in result.stdout
    assert "actual=ERROR" in result.stdout
    assert "Error: 6" in result.stdout


def test_target_error_status_is_error(
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(
        default={"stdout": skill_call_stdout("my-skill", status="error"), "exit": 0}
    )
    result = evaluate()
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "actual=ERROR" in result.stdout
    assert "Error: target skill call failed: denied" in result.stdout
    assert "Error: 6" in result.stdout


def test_running_target_call_without_completion_is_error(
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(
        default={"stdout": skill_call_stdout("my-skill", status="running"), "exit": 0}
    )
    result = evaluate()
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "Error: target skill call did not reach a terminal status" in result.stdout


def test_failed_other_skill_call_is_not_reported_as_loaded(
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(
        default={
            "stdout": skill_call_stdout("another-skill", status="error"),
            "exit": 0,
        }
    )
    result = evaluate()
    assert result.returncode == 1, result.stdout
    assert "FAIL direct-request" in result.stdout
    assert "actual=false" in result.stdout
    assert "Diagnostic: other skill call failed: another-skill" in result.stdout
    assert "other skill loaded: another-skill" not in result.stdout


def test_other_skill_call_does_not_change_completed_target_result(
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(
        default={
            "stdout": skill_call_stdout("another-skill")
            + skill_call_stdout("my-skill"),
            "exit": 0,
        }
    )
    result = evaluate()
    assert result.returncode == 1, result.stdout
    assert "PASS direct-request" in result.stdout
    assert "FAIL adjacent-task" in result.stdout
    assert "actual=true" in result.stdout
    assert "Diagnostic: other skill loaded: another-skill" in result.stdout


def test_malformed_transcript_is_error(
    write_spec: Callable[..., Path],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(default={"stdout": "{ not json\n", "exit": 0})
    result = evaluate()
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "Error: transcript contained a malformed line" in result.stdout
    assert "Error: 6" in result.stdout


def test_run_level_error_event_alone_is_error(
    write_spec: Callable[..., Path],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    error_event = json.dumps(
        {
            "type": "error",
            "timestamp": 2,
            "sessionID": "ses_probe",
            "error": {"type": "unknown", "message": "probe failed"},
        }
    )
    write_spec(default={"stdout": error_event + "\n", "exit": 0})
    result = evaluate()
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "Error: probe failed" in result.stdout
    assert "Error: 6" in result.stdout


def test_nonzero_exit_after_completed_target_call_still_triggers(
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(default={"stdout": skill_call_stdout("my-skill"), "exit": 1})
    result = evaluate()
    assert result.returncode == 1, result.stdout
    assert "PASS direct-request" in result.stdout
    assert "FAIL adjacent-task" in result.stdout
    assert "actual=true" in result.stdout
    assert "Note: OpenCode exited with 1 after the target skill call" in result.stdout


def test_error_takes_precedence_over_failure_in_report_and_exit_code(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts: dict[str, Response] = {}
    for case in cases.values():
        # Expected positives error out; expected negatives trigger and fail.
        status = "error" if case["expect"] else "completed"
        prompts[case["prompt"]] = {
            "stdout": skill_call_stdout("my-skill", status=status)
        }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "FAIL adjacent-task" in result.stdout
    assert "Passed: 0" in result.stdout
    assert "Failed: 3" in result.stdout
    assert "Error: 3" in result.stdout


def test_each_case_and_repeat_gets_a_fresh_project(
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    probe_config: Callable[[Path], dict[str, Any]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--repeats", "2", "--jobs", "2", "--keep")
    assert result.returncode == 0, result.stderr
    probes = probe_directories()
    assert len(probes) == len(cases) * 2
    assert len(set(probes)) == len(probes)
    prompts = [
        (probe / "fake-prompt.txt").read_text(encoding="utf-8") for probe in probes
    ]
    for case in cases.values():
        assert prompts.count(case["prompt"]) == 2
    case_by_prompt = {case["prompt"]: case for case in cases.values()}
    agent_names: set[str] = set()
    for probe in probes:
        config = probe_config(probe)
        assert len(config["agents"]) == 1
        agent_names.update(config["agents"])
        skills = probe / ".opencode" / "skills"
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        assert sorted(
            path.name for path in skills.iterdir() if path.is_dir()
        ) == sorted(["my-skill", *case_by_prompt[prompt]["available"]])
    assert len(agent_names) == len(probes)


def test_stable_repeats_pass_and_report_every_actual(
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--repeats", "2")
    assert result.returncode == 0, result.stderr
    assert (
        "PASS direct-request expected=true actual=true,true matched=2/2"
        in result.stdout
    )
    assert (
        "PASS adjacent-task expected=false actual=false,false matched=2/2"
        in result.stdout
    )
    assert "Passed: 6" in result.stdout
    assert "Failed: 0" in result.stdout
    assert "Error: 0" in result.stdout
    assert "Cases: 6" in result.stdout
    assert "Runs: 12" in result.stdout


def test_mixed_repeats_fail_with_all_actuals(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    opencode_env["FAKE_OPENCODE_STATE"] = str(tmp_path / "state")
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = [
        {"stdout": skill_call_stdout("my-skill")},
        {"stdout": "", "exit": 0},
    ]
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate("--repeats", "2")
    assert result.returncode == 1, result.stdout
    assert (
        "FAIL direct-request expected=true actual=true,false matched=1/2"
        in result.stdout
    )
    assert "Passed: 5" in result.stdout
    assert "Failed: 1" in result.stdout
    assert "Error: 0" in result.stdout
    assert "Runs: 12" in result.stdout


def test_negative_case_over_triggering_on_one_repeat_fails(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    opencode_env["FAKE_OPENCODE_STATE"] = str(tmp_path / "state")
    prompts = triggering_prompts()
    prompts[cases["adjacent-task"]["prompt"]] = [
        {"stdout": skill_call_stdout("my-skill")},
        {"stdout": "", "exit": 0},
    ]
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate("--repeats", "2")
    assert result.returncode == 1, result.stdout
    assert (
        "FAIL adjacent-task expected=false actual=true,false matched=1/2"
        in result.stdout
    )
    assert "Passed: 5" in result.stdout
    assert "Failed: 1" in result.stdout
    assert "Error: 0" in result.stdout


def test_undecidable_repeat_is_error_with_match_count(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    opencode_env["FAKE_OPENCODE_STATE"] = str(tmp_path / "state")
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = [
        {"stdout": skill_call_stdout("my-skill")},
        {"stdout": skill_call_stdout("my-skill", status="error"), "exit": 0},
    ]
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate("--repeats", "2")
    assert result.returncode == 2, result.stdout
    assert (
        "ERROR direct-request expected=true actual=true,ERROR matched=1/2"
        in result.stdout
    )
    assert "Run 2: Error: target skill call failed: denied" in result.stdout
    assert "Passed: 5" in result.stdout
    assert "Failed: 0" in result.stdout
    assert "Error: 1" in result.stdout


def test_undecidable_repeat_outranks_mismatch_in_the_same_case(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    opencode_env["FAKE_OPENCODE_STATE"] = str(tmp_path / "state")
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = [
        {"stdout": "", "exit": 0},
        {"stdout": skill_call_stdout("my-skill", status="error"), "exit": 0},
    ]
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate("--repeats", "2")
    assert result.returncode == 2, result.stdout
    assert (
        "ERROR direct-request expected=true actual=false,ERROR matched=0/2"
        in result.stdout
    )
    assert "Passed: 5" in result.stdout
    assert "Failed: 0" in result.stdout
    assert "Error: 1" in result.stdout


def test_parallel_runs_every_case_and_repeat_at_once(
    tmp_path: Path,
    case_file: dict[str, Any],
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_cases: Callable[..., Path],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    _new_cases = {
        "direct-request": cases["direct-request"],
        "adjacent-task": cases["adjacent-task"],
    }
    cases.clear()
    cases.update(_new_cases)
    _new_case_file = {
        "competitors": {
            "translate-document": "Translate a document into another language."
        },
        "cases": cases,
    }
    case_file.clear()
    case_file.update(_new_case_file)
    write_cases(case_file)
    prompts: dict[str, Response] = {
        case["prompt"]: {
            "stdout": skill_call_stdout("my-skill") if case["expect"] else "",
            "sleep": 0.1,
        }
        for case in cases.values()
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    events = tmp_path / "events.jsonl"
    opencode_env["FAKE_OPENCODE_EVENT_LOG"] = str(events)
    opencode_env["FAKE_OPENCODE_PEER_DIR"] = str(tmp_path / "peers")
    opencode_env["FAKE_OPENCODE_EXPECT_PEERS"] = "4"
    result = evaluate("--repeats", "2", "--parallel")
    assert result.returncode == 0, result.stderr
    spans = probe_spans(events)
    assert len(spans) == 4
    assert max_overlap(spans) == 4
    assert "Runs: 4" in result.stdout


def test_jobs_bounds_concurrent_probes(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts: dict[str, Response] = {
        case["prompt"]: {
            "stdout": skill_call_stdout("my-skill") if case["expect"] else "",
            "sleep": 0.1,
        }
        for case in cases.values()
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    events = tmp_path / "events.jsonl"
    opencode_env["FAKE_OPENCODE_EVENT_LOG"] = str(events)
    opencode_env["FAKE_OPENCODE_PEER_DIR"] = str(tmp_path / "peers")
    opencode_env["FAKE_OPENCODE_EXPECT_PEERS"] = "2"
    result = evaluate("--repeats", "2", "--jobs", "2")
    assert result.returncode == 0, result.stderr
    spans = probe_spans(events)
    assert len(spans) == len(cases) * 2
    assert max_overlap(spans) == 2
    assert "Runs: 12" in result.stdout


def test_default_jobs_runs_one_probe_at_a_time(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts: dict[str, Response] = {
        case["prompt"]: {
            "stdout": skill_call_stdout("my-skill") if case["expect"] else "",
            "sleep": 0.1,
        }
        for case in cases.values()
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    events = tmp_path / "events.jsonl"
    opencode_env["FAKE_OPENCODE_EVENT_LOG"] = str(events)
    result = evaluate()
    assert result.returncode == 0, result.stderr
    spans = probe_spans(events)
    assert len(spans) == len(cases)
    assert max_overlap(spans) == 1
    assert "Runs: 6" in result.stdout


def test_each_case_gets_a_fresh_project_with_target_and_selected_competitors(
    skill: Path,
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    probe_config: Callable[[Path], dict[str, Any]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    probes = probe_directories()
    assert len(probes) == len(cases)
    assert len(set(probes)) == len(probes)
    case_by_prompt = {case["prompt"]: case for case in cases.values()}
    agent_names = set()
    for probe in probes:
        config = probe_config(probe)
        assert len(config["agents"]) == 1
        agent_name, definition = next(iter(config["agents"].items()))
        agent_names.add(agent_name)
        assert definition["mode"] == "all"
        skills = probe / ".opencode" / "skills"
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        assert sorted(
            path.name for path in skills.iterdir() if path.is_dir()
        ) == sorted(["my-skill", *case_by_prompt[prompt]["available"]])
        assert (skills / "my-skill" / "SKILL.md").read_text(encoding="utf-8") == (
            skill / "SKILL.md"
        ).read_text(encoding="utf-8")
    assert len(agent_names) == len(probes)


def test_probe_command_uses_json_agent_model_archived_and_stdin(
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    probe_config: Callable[[Path], dict[str, Any]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    for probe in probe_directories():
        invocation = json.loads(
            (probe / "fake-opencode.json").read_text(encoding="utf-8")
        )
        agent_name = next(iter(probe_config(probe)["agents"]))
        assert invocation["arguments"] == [
            "run",
            "--format",
            "json",
            "--agent",
            agent_name,
            "--model",
            "test/model",
            "--archived",
        ]
        assert invocation["cwd"] == str(probe)
        assert invocation["pwd"] == str(probe)
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        assert prompt in {case["prompt"] for case in cases.values()}


def test_keep_probe_directories_keep_config_transcript_and_stderr(
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    probes = probe_directories()
    assert len(probes) == len(cases)
    run_directory = probes[0].parent
    assert result.stdout.count("Run root:") == 1
    assert f"Run root: {run_directory} (kept)" in result.stdout
    assert "Transcript:" not in result.stdout
    assert "Stderr:" not in result.stdout
    for probe in probes:
        assert (probe / ".opencode" / "opencode.json").is_file()
        assert (probe / "transcript.jsonl").is_file()
        assert (probe / "stderr.txt").is_file()


def test_standalone_is_passed_through_to_opencode(
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep", "--standalone")
    assert result.returncode == 0, result.stderr
    for probe in probe_directories():
        invocation = json.loads(
            (probe / "fake-opencode.json").read_text(encoding="utf-8")
        )
        assert invocation["arguments"][-1] == "--standalone"
        assert "--archived" in invocation["arguments"]


def test_error_probe_directories_keep_transcript_and_stderr(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(default={"stdout": "", "stderr": "probe failed\n", "exit": 1})
    result = evaluate()
    assert result.returncode == 2, result.stdout
    probes = probe_directories()
    assert len(probes) == len(cases)
    run_directory = probes[0].parent
    assert result.stdout.count("Run root:") == 1
    assert f"Run root: {run_directory} (kept)" in result.stdout
    assert "Transcript:" not in result.stdout
    assert "Stderr:" not in result.stdout
    for probe in probes:
        assert (probe / ".opencode" / "opencode.json").is_file()
        assert (probe / "transcript.jsonl").is_file()
        assert (probe / "stderr.txt").read_text(encoding="utf-8") == "probe failed\n"


def test_staging_rejection_becomes_a_case_error_and_retains_probe(
    tmp_path: Path,
    skill: Path,
    cases: dict[str, Any],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    external = tmp_path / "outside"
    external.mkdir()
    (skill / "references").symlink_to(external)
    result = evaluate()
    assert result.returncode == 2, result.stdout + result.stderr
    assert "ERROR direct-request" in result.stdout
    assert (
        f"Error: skill runtime resource must not be a symlink: {skill / 'references'}"
        in result.stdout
    )
    assert "Error: 6" in result.stdout
    probes = probe_directories()
    assert len(probes) == len(cases)
    run_directory = probes[0].parent
    assert f"Run root: {run_directory} (kept)" in result.stdout
    assert "Warning:" not in result.stdout
    for probe in probes:
        assert (probe / ".opencode" / "skills" / "my-skill" / "SKILL.md").is_file()


def test_adapter_prepare_failure_becomes_a_case_error(
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    with mock.patch(
        "opencode_adapter.prepare_role",
        side_effect=OpenCodeError(
            "could not write OpenCode role configuration in probe: blocked"
        ),
    ):
        result = evaluate()
    assert result.returncode == 2, result.stdout + result.stderr
    assert "ERROR direct-request" in result.stdout
    assert (
        "Error: could not write OpenCode role configuration in probe: blocked"
        in result.stdout
    )
    assert "Error: 6" in result.stdout


def test_adapter_run_failure_becomes_a_case_error(
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    with mock.patch(
        "opencode_adapter.run_role",
        side_effect=OpenCodeError("could not run OpenCode in probe: blocked"),
    ):
        result = evaluate()
    assert result.returncode == 2, result.stdout + result.stderr
    assert "ERROR direct-request" in result.stdout
    assert "Error: could not run OpenCode in probe: blocked" in result.stdout
    assert "Error: 6" in result.stdout


def test_report_records_run_metadata(
    default_cases: Path,
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate()
    assert result.returncode == 0, result.stderr
    assert "Cases: 6" in result.stdout
    assert "Runs: 6" in result.stdout
    assert re.search("Total duration: \\d+\\.\\d{2}s", result.stdout)
    assert "Skill: my-skill" in result.stdout
    assert f"Case path: {default_cases}" in result.stdout
    assert re.search("Run root: .+ \\(deleted\\)", result.stdout)
    assert result.stdout.count("Run root:") == 1
    assert "Probe directory" not in result.stdout
    assert "Model: test/model" in result.stdout
    assert "OpenCode version: fake-opencode 9.9.9" in result.stdout


def test_passing_probe_directories_are_deleted_by_default(
    probe_root: Path,
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate()
    assert result.returncode == 0, result.stderr
    assert probe_directories() == []
    assert get_run_directories() == []
    assert result.stdout.count("Run root:") == 1
    assert re.search(f"Run root: {probe_root}/run-\\S+ \\(deleted\\)", result.stdout)
    assert "Probe directory" not in result.stdout
    assert "Warning:" not in result.stdout
    assert "Transcript:" not in result.stdout
    assert "Stderr:" not in result.stdout


def test_failing_probe_directories_are_retained_with_output(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(default={"stdout": "", "stderr": "probe note\n", "exit": 0})
    result = evaluate()
    assert result.returncode == 1, result.stdout
    failing_prompts = {case["prompt"] for case in cases.values() if case["expect"]}
    probes = probe_directories()
    assert len(probes) == len(failing_prompts)
    run_directory = probes[0].parent
    assert result.stdout.count("Run root:") == 1
    assert f"Run root: {run_directory} (kept)" in result.stdout
    assert "Warning:" not in result.stdout
    assert "Transcript:" not in result.stdout
    assert "Stderr:" not in result.stdout
    for probe in probes:
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        assert prompt in failing_prompts
        assert (probe / "transcript.jsonl").is_file()
        assert (probe / "stderr.txt").read_text(encoding="utf-8") == "probe note\n"


def test_failing_case_retains_every_repeat_directory(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    opencode_env["FAKE_OPENCODE_STATE"] = str(tmp_path / "state")
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = [
        {"stdout": skill_call_stdout("my-skill")},
        {"stdout": "", "exit": 0},
    ]
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate("--repeats", "2")
    assert result.returncode == 1, result.stdout
    probes = probe_directories()
    assert len(probes) == 2
    assert result.stdout.count("Run root:") == 1
    assert f"Run root: {probes[0].parent} (kept)" in result.stdout
    assert "Warning:" not in result.stdout
    for probe in probes:
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        assert prompt == cases["direct-request"]["prompt"]
        assert (probe / "transcript.jsonl").is_file()
        assert (probe / "stderr.txt").is_file()


def test_keep_reports_the_run_root_as_kept_without_a_warning(
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    assert f"Run root: {run_directories[0]} (kept)" in result.stdout
    assert "Warning:" not in result.stdout
    assert "Warning:" not in result.stderr


def test_errored_cases_keep_the_run_root_without_a_warning(
    write_spec: Callable[..., Path],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(default={"stdout": "", "stderr": "probe failed\n", "exit": 1})
    result = evaluate()
    assert result.returncode == 2, result.stdout
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    assert f"Run root: {run_directories[0]} (kept)" in result.stdout
    assert "Warning:" not in result.stdout
    assert "Warning:" not in result.stderr


def test_failed_probe_deletion_keeps_evidence_and_warns_on_stdout(
    cases: dict[str, Any],
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    with mock.patch("description_trigger.evaluate.remove_probe", return_value=False):
        result = evaluate()
    assert result.returncode == 0, result.stdout
    probes = probe_directories()
    assert len(probes) == len(cases)
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    assert f"Run root: {run_directories[0]} (kept)" in result.stdout
    assert "Warning:" in result.stdout
    assert "could not delete probe directory" in result.stdout
    assert "Warning:" not in result.stderr
    assert "warning" not in result.stderr.lower()


def test_failed_run_root_deletion_keeps_root_and_warns_on_stdout(
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    with mock.patch("pathlib.Path.rmdir", side_effect=OSError("blocked")):
        result = evaluate()
    assert result.returncode == 0, result.stdout
    assert probe_directories() == []
    run_directories = get_run_directories()
    assert len(run_directories) == 1
    assert f"Run root: {run_directories[0]} (kept)" in result.stdout
    assert "Warning:" in result.stdout
    assert "could not delete run root" in result.stdout
    assert "Warning:" not in result.stderr
    assert "warning" not in result.stderr.lower()


def test_report_is_rendered_after_cleanup(
    trigger_expected_cases: Callable[..., None],
    get_run_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    original_format_report = cli_module.format_report
    roots_at_render: list[list[Path]] = []

    def format_report(report: Any) -> str:
        roots_at_render.append(get_run_directories())
        return original_format_report(report)

    with mock.patch("description_trigger.cli.format_report", side_effect=format_report):
        result = evaluate()
    assert result.returncode == 0, result.stdout
    assert roots_at_render == [[]]
    assert re.search("Run root: .+ \\(deleted\\)", result.stdout)


def test_report_summary_uses_canonical_order_and_terminal_run_root(
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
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
    assert positions == sorted(positions)
    assert "Probe directory" not in result.stdout
    assert result.stdout.count("Run root:") == 1
    last_line = result.stdout.rstrip("\n").splitlines()[-1]
    assert last_line.startswith("  Run root: ")
    assert last_line.endswith(" (kept)")


def test_timeout_option_defaults_to_no_timeout(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = run_cli("evaluate", "--help")
    assert result.returncode == 0, result.stderr
    assert "--timeout" in result.stdout
    assert "default: None)" in result.stdout


def test_non_positive_timeout_is_rejected(
    marker_path: Path, evaluate: Callable[..., subprocess.CompletedProcess[str]]
) -> None:
    result = evaluate("--timeout", "0")
    assert result.returncode == 2
    assert "timeout must be greater than zero" in result.stderr
    assert not marker_path.exists(), "invalid timeout launched OpenCode"


@pytest.mark.parametrize("value", ["nan", "inf"], ids=["value=nan", "value=inf"])
def test_non_finite_timeout_is_rejected(
    value: str,
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
    marker_path: Path,
) -> None:
    result = evaluate("--timeout", value)

    assert result.returncode == 2
    assert "timeout must be finite" in result.stderr
    assert not marker_path.exists(), "invalid timeout launched OpenCode"


def test_timeout_before_target_call_is_error(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    hang(write_spec, cases, cases["direct-request"]["prompt"])
    started = time.monotonic()
    result = evaluate("--timeout", str(TEST_TIMEOUT))
    elapsed = time.monotonic() - started
    assert elapsed < 10
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert "expected=true" in result.stdout
    assert "actual=ERROR" in result.stdout
    assert "Error: OpenCode timed out before loading my-skill" in result.stdout
    assert (
        f"Diagnostic: probe timed out after {TEST_TIMEOUT}s; sent SIGTERM"
        in result.stdout
    )
    probe = timed_probe(probe_directories, cases, "direct-request")
    assert (probe / "transcript.jsonl").is_file()
    assert_process_stopped(probe)


def test_timeout_after_completed_target_call_triggers_with_note(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    hang(
        write_spec,
        cases,
        cases["direct-request"]["prompt"],
        stdout=skill_call_stdout("my-skill"),
    )
    started = time.monotonic()
    result = evaluate("--timeout", str(TEST_TIMEOUT), "--keep")
    elapsed = time.monotonic() - started
    assert elapsed < 10
    assert result.returncode == 1, result.stdout
    assert "PASS direct-request" in result.stdout
    assert "expected=true" in result.stdout
    assert "actual=true" in result.stdout
    assert "Note: OpenCode timed out after the target skill call" in result.stdout
    assert (
        f"Diagnostic: probe timed out after {TEST_TIMEOUT}s; sent SIGTERM"
        in result.stdout
    )
    probe = timed_probe(probe_directories, cases, "direct-request")
    assert (probe / "transcript.jsonl").is_file()
    assert_process_stopped(probe)


def test_hung_probe_gets_sigkill_after_grace_period(
    tmp_path: Path,
    cases: dict[str, Any],
    opencode_env: dict[str, str],
    write_spec: Callable[..., Path],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    marker = tmp_path / "sigterm-received"
    opencode_env["FAKE_OPENCODE_SIGTERM_MARKER"] = str(marker)
    hang(write_spec, cases, cases["direct-request"]["prompt"], ignore_sigterm=True)
    started = time.monotonic()
    result = evaluate("--timeout", str(TEST_TIMEOUT))
    elapsed = time.monotonic() - started
    assert result.returncode == 2, result.stdout
    assert "ERROR direct-request" in result.stdout
    assert marker.is_file(), "SIGTERM was not delivered"
    assert (
        f"Diagnostic: probe timed out after {TEST_TIMEOUT}s; sent SIGTERM, then SIGKILL\n"
        in result.stdout
    )
    assert elapsed >= TEST_TIMEOUT + TEST_GRACE_SECONDS - 0.1
    assert elapsed < 10
    assert_process_stopped(timed_probe(probe_directories, cases, "direct-request"))


def test_probe_contains_target_and_exactly_selected_competitors(
    skill: Path,
    case_file: dict[str, Any],
    cases: dict[str, Any],
    write_cases: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases["direct-request"]["available"] = [
        "diagnose-build-failure",
        "translate-document",
    ]
    write_cases(case_file)
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    probes = probe_directories()
    assert len(probes) == len(cases)
    case_by_prompt = {case["prompt"]: case for case in cases.values()}
    for probe in probes:
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        case = case_by_prompt[prompt]
        skills = probe / ".opencode" / "skills"
        assert sorted(
            path.name for path in skills.iterdir() if path.is_dir()
        ) == sorted(["my-skill", *case["available"]])
        assert (skills / "my-skill" / "SKILL.md").read_text(encoding="utf-8") == (
            skill / "SKILL.md"
        ).read_text(encoding="utf-8")
        for competitor in case["available"]:
            competitor_dir = skills / competitor
            assert sorted(path.name for path in competitor_dir.iterdir()) == [
                "SKILL.md"
            ]
        for competitor in case_file["competitors"]:
            if competitor not in case["available"]:
                assert not (skills / competitor).exists(), (
                    f"unselected competitor {competitor} staged"
                )


def test_generated_competitor_manifests_are_sparse_declared_and_neutral(
    case_file: dict[str, Any],
    cases: dict[str, Any],
    write_cases: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    description = 'Translate: "quoted" documents.\nKeep the layout.'
    case_file["competitors"]["translate-document"] = description
    cases["direct-request"]["available"] = [
        "diagnose-build-failure",
        "translate-document",
    ]
    write_cases(case_file)
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    case_by_prompt = {case["prompt"]: case for case in cases.values()}
    for probe in probe_directories():
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        case = case_by_prompt[prompt]
        for name in case["available"]:
            manifest = (probe / ".opencode" / "skills" / name / "SKILL.md").read_text(
                encoding="utf-8"
            )
            lines = manifest.splitlines()
            assert lines[0] == "---"
            closing = lines.index("---", 1)
            frontmatter = lines[1:closing]
            assert [line.split(":", 1)[0] for line in frontmatter] == [
                "name",
                "description",
            ]
            assert frontmatter[0] == f"name: {name}"
            declared = case_file["competitors"][name]
            encoded = frontmatter[1].split(": ", 1)[1]
            assert json.loads(encoded) == declared
            body = "\n".join(lines[closing + 1 :]).strip()
            assert body, "competitor body is empty"
            lowered = body.lower()
            for forbidden in (
                "evaluation",
                "placeholder",
                "my-skill",
                "translate-document",
                "diagnose-build-failure",
            ):
                assert forbidden not in lowered


def test_probe_permissions_allow_target_and_advertised_competitors_only(
    case_file: dict[str, Any],
    cases: dict[str, Any],
    write_cases: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    probe_directories: Callable[[], list[Path]],
    probe_config: Callable[[Path], dict[str, Any]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases["direct-request"]["available"] = [
        "diagnose-build-failure",
        "translate-document",
    ]
    write_cases(case_file)
    trigger_expected_cases()
    result = evaluate("--keep")
    assert result.returncode == 0, result.stderr
    case_by_prompt = {case["prompt"]: case for case in cases.values()}
    for probe in probe_directories():
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        case = case_by_prompt[prompt]
        config = probe_config(probe)
        definition = next(iter(config["agents"].values()))
        permissions = definition["permissions"]
        assert permissions[0] == {"action": "*", "resource": "*", "effect": "deny"}
        assert all(rule["action"] == "skill" for rule in permissions[1:]), permissions
        allowed = sorted(
            (rule["action"], rule["resource"])
            for rule in permissions
            if rule["effect"] == "allow"
        )
        assert allowed == sorted(
            [("skill", "my-skill"), *(("skill", name) for name in case["available"])]
        )


def test_negative_passes_when_only_a_competitor_loads(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["adjacent-task"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS adjacent-task expected=false actual=false" in result.stdout
    assert "Diagnostic: other skill loaded: translate-document" in result.stdout


def test_negative_fails_when_competitor_and_target_load(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["adjacent-task"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document")
        + skill_call_stdout("my-skill"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 1, result.stdout + result.stderr
    assert "FAIL adjacent-task expected=false actual=true" in result.stdout
    assert "Diagnostic: other skill loaded: translate-document" in result.stdout


def test_positive_fails_when_only_a_competitor_loads(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 1, result.stdout + result.stderr
    assert "FAIL direct-request expected=true actual=false" in result.stdout
    assert "Diagnostic: other skill loaded: translate-document" in result.stdout


def test_positive_passes_when_target_and_competitor_load(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document")
        + skill_call_stdout("my-skill"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS direct-request expected=true actual=true" in result.stdout
    assert "Diagnostic: other skill loaded: translate-document" in result.stdout


def test_competitor_call_error_is_only_a_diagnostic(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["adjacent-task"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document", status="error"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS adjacent-task expected=false actual=false" in result.stdout
    assert "Diagnostic: other skill call failed: translate-document" in result.stdout
    assert "Error: 0" in result.stdout


def test_competitor_incomplete_call_does_not_alter_verdict(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document", status="running")
        + skill_call_stdout("my-skill"),
        "exit": 0,
    }
    prompts[cases["adjacent-task"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document", status="running"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS direct-request expected=true actual=true" in result.stdout
    assert "PASS adjacent-task expected=false actual=false" in result.stdout
    assert "Diagnostic: other skill call: translate-document (running)" in result.stdout
    assert "Error: 0" in result.stdout


def test_competitor_timeout_status_is_only_a_diagnostic(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["adjacent-task"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document", status="timeout"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS adjacent-task expected=false actual=false" in result.stdout
    assert "Diagnostic: other skill call: translate-document (timeout)" in result.stdout
    assert "Error: 0" in result.stdout


def test_target_error_remains_error_when_competitor_completed(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    skill_call_stdout: Callable[..., str],
    triggering_prompts: Callable[[], dict[str, Response]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    prompts = triggering_prompts()
    prompts[cases["direct-request"]["prompt"]] = {
        "stdout": skill_call_stdout("translate-document")
        + skill_call_stdout("my-skill", status="error"),
        "exit": 0,
    }
    write_spec(prompts=prompts, default={"stdout": "", "exit": 0})
    result = evaluate()
    assert result.returncode == 2, result.stdout + result.stderr
    assert "ERROR direct-request expected=true" in result.stdout
    assert "Error: target skill call failed: denied" in result.stdout
    assert "Diagnostic: other skill loaded: translate-document" in result.stdout


def test_every_case_line_reports_available_competitors_in_stable_order(
    case_file: dict[str, Any],
    cases: dict[str, Any],
    write_cases: Callable[..., Path],
    trigger_expected_cases: Callable[..., None],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    cases["direct-request"]["available"] = [
        "translate-document",
        "diagnose-build-failure",
    ]
    write_cases(case_file)
    trigger_expected_cases()
    result = evaluate()
    assert result.returncode == 0, result.stderr
    case_lines = {
        line.split()[1]: line
        for line in result.stdout.splitlines()
        if line.startswith(("PASS ", "FAIL ", "ERROR "))
    }
    assert sorted(case_lines) == sorted(cases)
    assert (
        "available=diagnose-build-failure,translate-document"
        in case_lines["direct-request"]
    )
    assert "available=diagnose-build-failure" in case_lines["out-of-scope-keyword"]
    for case_id in cases:
        assert "available=" in case_lines[case_id]


def test_failed_probes_retain_generated_competitor_skills(
    case_file: dict[str, Any],
    cases: dict[str, Any],
    probe_directories: Callable[[], list[Path]],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    result = evaluate()
    assert result.returncode == 1, result.stdout + result.stderr
    positive_cases = {case["prompt"]: case for case in cases.values() if case["expect"]}
    probes = probe_directories()
    assert len(probes) == len(positive_cases)
    for probe in probes:
        prompt = (probe / "fake-prompt.txt").read_text(encoding="utf-8")
        case = positive_cases[prompt]
        skills = probe / ".opencode" / "skills"
        assert sorted(
            path.name for path in skills.iterdir() if path.is_dir()
        ) == sorted(["my-skill", *case["available"]])
        for name in case["available"]:
            manifest = (skills / name / "SKILL.md").read_text(encoding="utf-8")
            assert f"name: {name}" in manifest
            assert (
                json.loads(manifest.splitlines()[2].split(": ", 1)[1])
                == case_file["competitors"][name]
            )


def test_synthetic_probe_loads_target_skill_under_deny_all(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    write_spec(
        prompts={
            case["prompt"]: verify_probe_response(case)
            for case in cases.values()
            if case["expect"]
        },
        default={"stdout": "", "exit": 0},
    )
    result = evaluate()
    assert result.returncode == 0, result.stderr
    assert "PASS direct-request" in result.stdout
    assert "Passed: 6" in result.stdout


def test_synthetic_fixture_reports_pass_fail_and_error_exit_codes(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
    evaluate: Callable[..., subprocess.CompletedProcess[str]],
) -> None:
    assert len(cases) == 6
    assert sum(case["expect"] for case in cases.values()) == 3

    # PASS: every positive verifies the deny-all probe and loads the target
    # skill; every negative finishes cleanly without a target call.
    write_spec(
        prompts={
            case["prompt"]: verify_probe_response(case)
            for case in cases.values()
            if case["expect"]
        },
        default={"stdout": "", "exit": 0},
    )
    passed = evaluate("--jobs", "2")
    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert "PASS direct-request expected=true actual=true" in passed.stdout
    assert "PASS adjacent-task expected=false actual=false" in passed.stdout
    assert "Passed: 6" in passed.stdout
    assert "Failed: 0" in passed.stdout
    assert "Error: 0" in passed.stdout

    # FAIL: no prompt triggers, so every positive under-triggers while
    # every negative still passes.
    write_spec(default={"stdout": "", "exit": 0})
    failed = evaluate("--jobs", "2")
    assert failed.returncode == 1, failed.stdout + failed.stderr
    assert "FAIL direct-request expected=true actual=false" in failed.stdout
    assert "PASS adjacent-task expected=false actual=false" in failed.stdout
    assert "Passed: 3" in failed.stdout
    assert "Failed: 3" in failed.stdout
    assert "Error: 0" in failed.stdout

    # ERROR: OpenCode exits non-zero before any target call, so every case
    # is undecided and ERROR outranks FAIL.
    write_spec(default={"stdout": "", "stderr": "probe failed\n", "exit": 1})
    errored = evaluate("--jobs", "2")
    assert errored.returncode == 2, errored.stdout + errored.stderr
    assert "ERROR direct-request expected=true actual=ERROR" in errored.stdout
    assert "ERROR adjacent-task expected=false actual=ERROR" in errored.stdout
    assert "Passed: 0" in errored.stdout
    assert "Failed: 0" in errored.stdout
    assert "Error: 6" in errored.stdout
