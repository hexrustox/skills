"""Prepare an isolated target workspace and run an OpenCode agent.

The shared OpenCode adapter owns role preparation, process launch, version
probing, timeout cleanup, agent configuration, and permission-profile
composition; the layout module owns run locations and workspace staging, and
this module owns role permission intent and artifact inputs.
"""

from __future__ import annotations

from pathlib import Path

import opencode_adapter

from output_eval.layout import (
    Artifact,
    CaseLayout,
    StagingError,
    target_edit_protected_paths,
)
from output_eval.suite import (
    ASSERTION_FILE,
    FIXTURE_DIR,
    EvalCase,
    EvalSuite,
)

TARGET_AGENT_PREFIX = "output-eval-target"
TARGET_AGENT_DESCRIPTION = "Isolated skill output evaluation target."


class EvaluationError(Exception):
    """Raised when an evaluation agent cannot be prepared or launched."""


def prepare_case(
    suite: EvalSuite, case: EvalCase, layout: CaseLayout
) -> opencode_adapter.Role:
    """Create one case's artifacts and target workspace; prepare its role."""
    try:
        layout.create_case_directory()
    except OSError as error:
        raise EvaluationError(
            f"could not create case directory {layout.directory}: {error}"
        ) from error

    try:
        layout.write(
            Artifact.ASSERTION,
            (case.path / ASSERTION_FILE).read_text(encoding="utf-8"),
        )
        layout.write(Artifact.PROMPT, case.prompt)
        layout.create_workspace()
        layout.stage_fixtures(case.path / FIXTURE_DIR, case.fixtures)
        layout.stage_skill_resources(suite.skill_dir)
    except StagingError as error:
        raise EvaluationError(str(error)) from error
    except OSError as error:
        raise EvaluationError(str(error)) from error

    try:
        return opencode_adapter.prepare_role(
            TARGET_AGENT_PREFIX,
            TARGET_AGENT_DESCRIPTION,
            layout.workspace,
            target_profile(layout.workspace, suite.skill_id),
        )
    except opencode_adapter.OpenCodeError as error:
        raise _translate_adapter_error(error) from error


def run_target(
    role: opencode_adapter.Role,
    model: str,
    prompt: str,
    *,
    timeout: float | None,
    standalone: bool,
) -> opencode_adapter.RoleRun:
    """Run the prepared target role through the shared OpenCode adapter."""
    try:
        return opencode_adapter.run_role(
            role,
            prompt,
            model,
            timeout,
            standalone=standalone,
        )
    except opencode_adapter.OpenCodeError as error:
        raise _translate_adapter_error(error) from error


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
        raise _translate_adapter_error(error) from error


def read_opencode_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        return opencode_adapter.read_version()
    except opencode_adapter.OpenCodeError as error:
        raise _translate_adapter_error(error) from error


def combined_prompt(skill_id: str, prompt: str) -> str:
    """Prepend the explicit skill-load instruction to the literal prompt."""
    return (
        f"Use the skill tool to load the {skill_id} skill, then complete this request.\n"
        f"\n{prompt}"
    )


def format_seconds(value: float) -> str:
    """Render a duration without a trailing zero for whole seconds."""
    return f"{float(value):g}s"


def target_profile(
    workspace: Path, skill_id: str
) -> opencode_adapter.PermissionProfile:
    """Declare the target role's permission intent from its workspace."""
    profile = opencode_adapter.PermissionProfile(workspace)
    profile.allow_directory("read", ".")
    profile.allow_action("glob")
    profile.allow_action("grep")
    profile.allow_directory("edit", ".", exclude=target_edit_protected_paths())
    profile.allow_skill(skill_id)
    return profile


def _translate_adapter_error(
    error: opencode_adapter.OpenCodeError,
) -> EvaluationError:
    """Translate an adapter failure into the tool's evaluation error."""
    return EvaluationError(str(error))
