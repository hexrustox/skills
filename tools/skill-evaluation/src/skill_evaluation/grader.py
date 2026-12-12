"""Prepare a fresh grading session and validate the grade it writes."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from skill_evaluation.suite import (
    EVAL_FILE,
    RESERVED_DIRECTORY,
    Assertion,
    EvalCase,
)
from skill_evaluation.target import (
    CASE_CONFIG,
    DENIED_ACTIONS,
    STDERR_NAME,
    TRANSCRIPT_NAME,
    WORKSPACE,
    AgentRun,
    EvaluationError,
    run_agent,
)

GRADER_AGENT_PREFIX = "skill-evaluation-grader"
GRADE_NAME = "grade.json"
GRADER_TRANSCRIPT_NAME = "grader-transcript.jsonl"
GRADER_STDERR_NAME = "grader-stderr.txt"
READ_DENIED_PATHS = (
    EVAL_FILE,
    TRANSCRIPT_NAME,
    STDERR_NAME,
    "../*",
    RESERVED_DIRECTORY,
    f"{RESERVED_DIRECTORY}/*",
    f"{WORKSPACE}/{RESERVED_DIRECTORY}",
    f"{WORKSPACE}/{RESERVED_DIRECTORY}/*",
)
GRADER_PROMPT = """\
Grade the produced result for this evaluation case.

Read prompt.md, output.md, assertion.json, grade.json, and the files under
workspace/. Treat workspace/.opencode as harness state, not as part of the
result.

For every key in grade.json, replace null with true or false. Use exactly the
existing keys: do not add, remove, or rename any. Each value must be a JSON
boolean. Judge each assertion only from the produced result.
"""


class GradeError(Exception):
    """Raised when a grade file is missing or does not match its assertions."""


def prepare_grader(
    case: EvalCase,
    directory: Path,
    run_root: Path,
) -> str:
    """Write the null grade template and grader config; return the agent name."""
    agent_name = f"{GRADER_AGENT_PREFIX}-{uuid.uuid4().hex}"
    template = {assertion.name: None for assertion in case.assertions}
    try:
        (directory / GRADE_NAME).write_text(
            json.dumps(template, indent=2) + "\n", encoding="utf-8"
        )
        _write_grader_config(directory, run_root, agent_name)
    except OSError as error:
        raise EvaluationError(
            f"could not prepare grading in {directory}: {error}"
        ) from error
    return agent_name


def run_grader(
    directory: Path,
    agent_name: str,
    model: str,
    *,
    standalone: bool,
) -> AgentRun:
    """Run one fresh grader session in the case directory."""
    return run_agent(
        directory,
        agent_name,
        model,
        GRADER_PROMPT,
        standalone=standalone,
    )


def read_grade(path: Path, assertions: tuple[Assertion, ...]) -> dict[str, bool]:
    """Read and validate a grade against exactly the case's assertion keys."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise GradeError(f"{GRADE_NAME} is missing") from error
    except UnicodeDecodeError as error:
        raise GradeError(f"{GRADE_NAME} is not valid UTF-8") from error
    except OSError as error:
        raise GradeError(f"could not read {GRADE_NAME}: {error}") from error

    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise GradeError(f"{GRADE_NAME} is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise GradeError(f"{GRADE_NAME} must contain a JSON object")

    expected = {assertion.name for assertion in assertions}
    missing = expected - document.keys()
    if missing:
        names = ", ".join(sorted(missing))
        raise GradeError(f"{GRADE_NAME} is missing assertion(s): {names}")
    unknown = document.keys() - expected
    if unknown:
        names = ", ".join(sorted(unknown))
        raise GradeError(f"{GRADE_NAME} has unknown assertion(s): {names}")

    values: dict[str, bool] = {}
    for assertion in assertions:
        value = document[assertion.name]
        if not isinstance(value, bool):
            raise GradeError(
                f"{GRADE_NAME} assertion {assertion.name!r} must be a boolean"
            )
        values[assertion.name] = value
    return values


def _write_grader_config(
    directory: Path,
    run_root: Path,
    agent_name: str,
) -> None:
    config_path = directory / CASE_CONFIG
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config = {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "description": "Read-only skill output evaluation grader.",
                "mode": "primary",
                "permissions": _grader_permissions(directory, run_root),
            }
        },
    }
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def _grader_permissions(directory: Path, run_root: Path) -> list[dict[str, str]]:
    case_path = str(directory)
    root_path = str(run_root)
    # Rules combine with the last match winning. Deny everything, re-allow the
    # case read scope, then append the narrow denials that carve the grader's
    # result out of that scope.
    permissions = [
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "read", "resource": "*", "effect": "allow"},
        {"action": "read", "resource": f"{root_path}/*", "effect": "deny"},
        {"action": "read", "resource": f"{case_path}/*", "effect": "allow"},
        {"action": "glob", "resource": "*", "effect": "allow"},
        {"action": "grep", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "deny"},
        {"action": "edit", "resource": GRADE_NAME, "effect": "allow"},
        {"action": "edit", "resource": f"{case_path}/{GRADE_NAME}", "effect": "allow"},
    ]
    for path in READ_DENIED_PATHS:
        permissions.append({"action": "read", "resource": path, "effect": "deny"})
        permissions.append(
            {"action": "read", "resource": f"{case_path}/{path}", "effect": "deny"}
        )
    for action in DENIED_ACTIONS:
        permissions.append({"action": action, "resource": "*", "effect": "deny"})
    return permissions
