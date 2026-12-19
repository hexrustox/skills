"""Prepare an isolated target workspace and run an OpenCode agent.

The shared OpenCode adapter owns process launch, version probing, timeout
cleanup, agent configuration, and permission-profile composition; the layout
module owns run locations and workspace staging, and this module owns role
permission intent and artifact inputs.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import opencode_adapter

from output_eval.layout import (
    RESERVED_DESTINATIONS,
    RESERVED_DIRECTORY,
    Artifact,
    CaseLayout,
    StagingError,
)
from output_eval.suite import (
    ASSERTION_FILE,
    FIXTURE_DIR,
    EvalCase,
    EvalSuite,
)

TARGET_AGENT_PREFIX = "output-eval-target"
PROTECTED_EDIT_PATHS = (
    RESERVED_DIRECTORY,
    *sorted(RESERVED_DESTINATIONS),
)


class EvaluationError(Exception):
    """Raised when an evaluation agent cannot be prepared or launched."""


def prepare_case(suite: EvalSuite, case: EvalCase, layout: CaseLayout) -> str:
    """Create one case's artifacts and target workspace; return its agent name."""
    try:
        layout.create_case_directory()
    except OSError as error:
        raise EvaluationError(
            f"could not create case directory {layout.directory}: {error}"
        ) from error

    layout.write(
        Artifact.ASSERTION,
        (case.path / ASSERTION_FILE).read_text(encoding="utf-8"),
    )
    layout.write(Artifact.PROMPT, case.prompt)
    layout.create_workspace()
    layout.stage_fixtures(case.path / FIXTURE_DIR, case.fixtures)
    try:
        layout.stage_skill_resources(suite.skill_dir)
    except StagingError as error:
        raise EvaluationError(str(error)) from error
    agent_name = _agent_name()
    _write_target_config(layout.workspace, agent_name, suite.skill_id)
    return agent_name


def run_agent(
    directory: Path,
    agent_name: str,
    model: str,
    prompt: str,
    *,
    timeout: float | None,
    standalone: bool,
) -> opencode_adapter.ProcessRun:
    """Run OpenCode once through the shared OpenCode adapter."""
    try:
        return opencode_adapter.run(
            directory,
            agent_name,
            model,
            prompt,
            timeout,
            standalone=standalone,
        )
    except opencode_adapter.OpenCodeError as error:
        raise EvaluationError(str(error)) from error


def read_opencode_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        return opencode_adapter.read_version()
    except opencode_adapter.OpenCodeError as error:
        raise EvaluationError(str(error)) from error


def combined_prompt(skill_id: str, prompt: str) -> str:
    """Prepend the explicit skill-load instruction to the literal prompt."""
    return (
        f"Use the skill tool to load the {skill_id} skill, then complete this request.\n"
        f"\n{prompt}"
    )


def format_seconds(value: float) -> str:
    """Render a duration without a trailing zero for whole seconds."""
    return f"{float(value):g}s"


def _write_target_config(workspace: Path, agent_name: str, skill_id: str) -> None:
    try:
        opencode_adapter.write_agent_config(
            workspace,
            agent_name,
            "Isolated skill output evaluation target.",
            target_profile(workspace, skill_id),
        )
    except opencode_adapter.OpenCodeError as error:
        raise EvaluationError(str(error)) from error


def target_profile(
    workspace: Path, skill_id: str
) -> opencode_adapter.PermissionProfile:
    """Declare the target role's permission intent from its workspace."""
    profile = opencode_adapter.PermissionProfile(workspace)
    profile.allow_directory("read", ".")
    profile.allow_action("glob")
    profile.allow_action("grep")
    profile.allow_directory("edit", ".", exclude=PROTECTED_EDIT_PATHS)
    profile.allow_skill(skill_id)
    return profile


def _agent_name() -> str:
    return f"{TARGET_AGENT_PREFIX}-{uuid.uuid4().hex}"
