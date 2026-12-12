"""Prepare an isolated target workspace and run the target agent."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from skill_evaluation.suite import (
    ASSERTION_FILE,
    EVAL_FILE,
    FIXTURE_DIR,
    RESERVED_DESTINATIONS,
    RESERVED_DIRECTORY,
    EvalCase,
    EvalSuite,
)

TARGET_AGENT_PREFIX = "skill-evaluation-target"
# Keep the config inside the workspace so the target's location is the
# workspace and the case-level eval and assertion artifacts stay external.
CASE_CONFIG = Path(".opencode") / "opencode.json"
SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
RUNTIME_DIRECTORIES = ("references", "scripts", "assets", "agents")
WORKSPACE = "workspace"
PROMPT_NAME = "prompt.md"
OUTPUT_NAME = "output.md"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
PROTECTED_EDIT_PATHS = (
    RESERVED_DIRECTORY,
    f"{RESERVED_DIRECTORY}/*",
    *sorted(RESERVED_DESTINATIONS),
)
DENIED_ACTIONS = (
    "external_directory",
    "shell",
    "webfetch",
    "websearch",
    "subagent",
    "question",
    "mcp",
    "opencode_list_mcp_resources",
    "opencode_read_mcp_resource",
    "generate_image",
    "execute",
)


class EvaluationError(Exception):
    """Raised when an evaluation target cannot be prepared or launched."""


@dataclass(frozen=True)
class TargetRun:
    """The captured outcome of one target process."""

    returncode: int
    stdout: str
    stderr: str


def prepare_case(suite: EvalSuite, case: EvalCase, directory: Path) -> str:
    """Create one case's artifacts and target workspace; return its agent name."""
    try:
        directory.mkdir()
    except OSError as error:
        raise EvaluationError(
            f"could not create case directory {directory}: {error}"
        ) from error

    shutil.copy2(case.path / EVAL_FILE, directory / EVAL_FILE)
    shutil.copy2(case.path / ASSERTION_FILE, directory / ASSERTION_FILE)
    (directory / PROMPT_NAME).write_text(case.prompt, encoding="utf-8")

    workspace = directory / WORKSPACE
    workspace.mkdir()
    _copy_fixtures(case, workspace)
    _install_skill(suite.skill_dir, suite.skill_id, workspace)
    agent_name = _agent_name()
    _write_target_config(workspace, agent_name, suite.skill_id)
    return agent_name


def run_target(
    workspace: Path,
    agent_name: str,
    model: str,
    prompt: str,
    *,
    standalone: bool,
) -> TargetRun:
    """Run OpenCode once in the case workspace and capture its streams."""
    command = [
        "opencode",
        "run",
        "--format",
        "json",
        "--agent",
        agent_name,
        "--model",
        model,
        "--archived",
    ]
    if standalone:
        command.append("--standalone")
    try:
        process = subprocess.Popen(
            command,
            cwd=workspace,
            env={**os.environ, "PWD": str(workspace)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        raise EvaluationError(
            f"could not run OpenCode in {workspace}: {error}"
        ) from error

    stdout, stderr = process.communicate(input=prompt)
    return TargetRun(returncode=process.returncode, stdout=stdout, stderr=stderr)


def combined_prompt(skill_id: str, prompt: str) -> str:
    """Prepend the explicit skill-load instruction to the literal prompt."""
    return (
        f"Use the skill tool to load the {skill_id} skill, then complete this request.\n"
        f"\n{prompt}"
    )


def _copy_fixtures(case: EvalCase, workspace: Path) -> None:
    for fixture in case.fixtures:
        source = case.path / FIXTURE_DIR / fixture.source
        destination = workspace / fixture.destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _install_skill(skill_dir: Path, skill_id: str, workspace: Path) -> None:
    target = workspace / SKILLS_RELATIVE_PATH / skill_id
    target.mkdir(parents=True)
    manifest = skill_dir / "SKILL.md"
    if manifest.is_symlink():
        raise EvaluationError(f"skill manifest must not be a symlink: {manifest}")
    shutil.copy2(manifest, target / "SKILL.md")
    for name in RUNTIME_DIRECTORIES:
        source = skill_dir / name
        if source.is_symlink():
            raise EvaluationError(
                f"skill runtime resource must not be a symlink: {source}"
            )
        if not source.exists():
            continue
        if not source.is_dir():
            raise EvaluationError(
                f"skill runtime resource must be a directory: {source}"
            )
        _require_no_symlinks(source)
        shutil.copytree(source, target / name)


def _require_no_symlinks(directory: Path) -> None:
    for root, directories, files in os.walk(directory, followlinks=False):
        for name in (*directories, *files):
            path = Path(root) / name
            if path.is_symlink():
                raise EvaluationError(
                    f"skill runtime resource must not contain a symlink: {path}"
                )


def _write_target_config(workspace: Path, agent_name: str, skill_id: str) -> None:
    config_path = workspace / CASE_CONFIG
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config = {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "description": "Isolated skill output evaluation target.",
                "mode": "primary",
                "permissions": _target_permissions(workspace, skill_id),
            }
        },
    }
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def _target_permissions(workspace: Path, skill_id: str) -> list[dict[str, str]]:
    absolute = str(workspace)
    # Internal read/edit resources are location-relative, so "*" covers the
    # workspace; the external_directory deny below blocks paths outside it.
    permissions = [
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "read", "resource": "*", "effect": "allow"},
        {"action": "read", "resource": f"{absolute}/*", "effect": "allow"},
        {"action": "read", "resource": ".opencode/skills/*", "effect": "allow"},
        {
            "action": "read",
            "resource": f"{absolute}/.opencode/skills/*",
            "effect": "allow",
        },
        {"action": "glob", "resource": "*", "effect": "allow"},
        {"action": "grep", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": f"{absolute}/*", "effect": "allow"},
    ]
    for path in PROTECTED_EDIT_PATHS:
        permissions.append({"action": "edit", "resource": path, "effect": "deny"})
        permissions.append(
            {"action": "edit", "resource": f"{absolute}/{path}", "effect": "deny"}
        )
    permissions.append({"action": "skill", "resource": skill_id, "effect": "allow"})
    for action in DENIED_ACTIONS:
        permissions.append({"action": action, "resource": "*", "effect": "deny"})
    return permissions


def _agent_name() -> str:
    return f"{TARGET_AGENT_PREFIX}-{uuid.uuid4().hex}"
