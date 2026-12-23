"""Prepare an isolated target workspace and run a target role.

The shared OpenCode adapter owns role preparation, process launch, version
reading, timeout cleanup, role configuration, and permission-profile
composition; the layout module owns run locations and workspace staging, and
this module owns role permission intent and artifact inputs.
"""

from __future__ import annotations

from pathlib import Path

import opencode_adapter

from output_eval.errors import EvaluationError, translate_adapter_error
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

TARGET_ROLE_PREFIX = "output-eval-target"
TARGET_ROLE_DESCRIPTION = "Isolated output-eval target role."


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
    except (StagingError, OSError) as error:
        raise EvaluationError(str(error)) from error

    try:
        return opencode_adapter.prepare_role(
            TARGET_ROLE_PREFIX,
            TARGET_ROLE_DESCRIPTION,
            layout.workspace,
            target_profile(layout.workspace, suite.skill_id),
        )
    except opencode_adapter.OpenCodeError as error:
        raise translate_adapter_error(error) from error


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
        raise translate_adapter_error(error) from error


def combined_prompt(skill_id: str, prompt: str) -> str:
    """Prepend the explicit skill-load instruction to the literal prompt."""
    return (
        f"Use the skill tool to load the {skill_id} skill, then complete this request.\n"
        f"\n{prompt}"
    )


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
    profile.allow_subagent(f"{TARGET_ROLE_PREFIX}-*")
    return profile
