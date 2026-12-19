"""Prepare a fresh grading session and validate the grade it writes."""

from __future__ import annotations

import json
from pathlib import Path

import opencode_adapter

from output_eval.errors import EvaluationError, translate_adapter_error
from output_eval.layout import (
    WORKSPACE_DIRECTORY,
    Artifact,
    CaseLayout,
    grader_hidden_read_paths,
    workspace_harness_path,
)
from output_eval.suite import (
    Assertion,
    EvalCase,
)

GRADER_AGENT_PREFIX = "output-eval-grader"
GRADER_ROLE_DESCRIPTION = "Read-only skill output evaluation grader."
_WORKSPACE = f"{WORKSPACE_DIRECTORY}/"
_GRADER_READ_ARTIFACTS = (
    f"{Artifact.PROMPT.value}, {Artifact.OUTPUT.value}, "
    f"{Artifact.ASSERTION.value}, {Artifact.GRADE.value}"
)
_GRADER_KEY_INSTRUCTION = (
    f"For every key in {Artifact.GRADE.value}, replace null with true or false. "
    "Use exactly the"
)
GRADER_PROMPT = f"""\
Grade the produced result for this evaluation case.

Read {_GRADER_READ_ARTIFACTS}, and the files under
{_WORKSPACE}. Treat {workspace_harness_path()} as harness state, not as part of the
result.

{_GRADER_KEY_INSTRUCTION}
existing keys: do not add, remove, or rename any. Each value must be a JSON
boolean. Judge each assertion only from the produced result.
"""


class GradeError(Exception):
    """Raised when a grade file is missing or does not match its assertions."""


def prepare_grader(
    case: EvalCase,
    layout: CaseLayout,
) -> opencode_adapter.Role:
    """Write the null grade template and prepare the grader role."""
    template = {assertion.name: None for assertion in case.assertions}
    try:
        layout.write(Artifact.GRADE, json.dumps(template, indent=2) + "\n")
    except OSError as error:
        raise EvaluationError(
            f"could not prepare grading in {layout.directory}: {error}"
        ) from error
    try:
        return opencode_adapter.prepare_role(
            GRADER_AGENT_PREFIX,
            GRADER_ROLE_DESCRIPTION,
            layout.directory,
            grader_profile(layout.directory),
        )
    except opencode_adapter.OpenCodeError as error:
        raise translate_adapter_error(error) from error


def run_grader(
    role: opencode_adapter.Role,
    model: str,
    *,
    timeout: float | None,
    standalone: bool,
) -> opencode_adapter.RoleRun:
    """Run one fresh grader session for the prepared grader role."""
    try:
        return opencode_adapter.run_role(
            role,
            GRADER_PROMPT,
            model,
            timeout,
            standalone=standalone,
        )
    except opencode_adapter.OpenCodeError as error:
        raise translate_adapter_error(error) from error


def read_grade(
    layout: CaseLayout, assertions: tuple[Assertion, ...]
) -> dict[str, bool]:
    """Read and validate a grade against exactly the case's assertion keys."""
    grade_name = Artifact.GRADE.value
    try:
        text = layout.read(Artifact.GRADE)
    except FileNotFoundError as error:
        raise GradeError(f"{grade_name} is missing") from error
    except UnicodeDecodeError as error:
        raise GradeError(f"{grade_name} is not valid UTF-8") from error
    except OSError as error:
        raise GradeError(f"could not read {grade_name}: {error}") from error

    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise GradeError(f"{grade_name} is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise GradeError(f"{grade_name} must contain a JSON object")

    expected = {assertion.name for assertion in assertions}
    missing = expected - document.keys()
    if missing:
        names = ", ".join(sorted(missing))
        raise GradeError(f"{grade_name} is missing assertion(s): {names}")
    unknown = document.keys() - expected
    if unknown:
        names = ", ".join(sorted(unknown))
        raise GradeError(f"{grade_name} has unknown assertion(s): {names}")

    values: dict[str, bool] = {}
    for assertion in assertions:
        value = document[assertion.name]
        if not isinstance(value, bool):
            raise GradeError(
                f"{grade_name} assertion {assertion.name!r} must be a boolean"
            )
        values[assertion.name] = value
    return values


def grader_profile(directory: Path) -> opencode_adapter.PermissionProfile:
    """Declare the grader role's permission intent from its case directory."""
    profile = opencode_adapter.PermissionProfile(directory)
    profile.allow_directory("read", ".", exclude=grader_hidden_read_paths())
    profile.allow_action("glob")
    profile.allow_action("grep")
    profile.allow_file("edit", Artifact.GRADE.value)
    return profile
