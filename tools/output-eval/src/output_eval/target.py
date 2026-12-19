"""Prepare an isolated target workspace and run an OpenCode agent.

The shared OpenCode adapter owns process launch, version probing, timeout
cleanup, and agent configuration; this module owns workspace layout,
permission policy, and artifact inputs.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

import opencode_adapter

from output_eval.suite import (
    ASSERTION_FILE,
    FIXTURE_DIR,
    RESERVED_DESTINATIONS,
    RESERVED_DIRECTORY,
    SKILL_FILE,
    SPEC_FILE,
    EvalCase,
    EvalSuite,
)

TARGET_AGENT_PREFIX = "output-eval-target"
CONFIG_RELATIVE_PATH = Path(".opencode") / "opencode.json"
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
    """Raised when an evaluation agent cannot be prepared or launched."""


def prepare_case(suite: EvalSuite, case: EvalCase, directory: Path) -> str:
    """Create one case's artifacts and target workspace; return its agent name."""
    try:
        directory.mkdir()
    except OSError as error:
        raise EvaluationError(
            f"could not create case directory {directory}: {error}"
        ) from error

    shutil.copy2(case.path / ASSERTION_FILE, directory / ASSERTION_FILE)
    (directory / PROMPT_NAME).write_text(case.prompt, encoding="utf-8")

    workspace = directory / WORKSPACE
    workspace.mkdir()
    _copy_fixtures(case, workspace)
    copy_skill_resources(
        suite.skill_dir, workspace / SKILLS_RELATIVE_PATH / suite.skill_id
    )
    agent_name = _agent_name()
    _write_target_config(workspace, agent_name, suite.skill_id)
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


def workspace_file_digests(workspace: Path) -> dict[str, str | None]:
    """Return a content digest for every regular file in a workspace."""
    digests: dict[str, str | None] = {}
    for root, directories, files in os.walk(workspace, followlinks=False):
        directories.sort()
        for name in sorted(files):
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(workspace).as_posix()
            try:
                digests[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                digests[relative] = None
    return digests


def _copy_fixtures(case: EvalCase, workspace: Path) -> None:
    for fixture in case.fixtures:
        source = case.path / FIXTURE_DIR / fixture.source
        destination = workspace / fixture.destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def copy_skill_resources(
    skill_dir: Path,
    destination: Path,
    *,
    include_spec: bool = False,
) -> None:
    """Copy a skill's runtime resources, optionally including its SPEC."""
    destination.mkdir(parents=True)
    manifest = skill_dir / SKILL_FILE
    if manifest.is_symlink():
        raise EvaluationError(f"skill manifest must not be a symlink: {manifest}")
    shutil.copy2(manifest, destination / SKILL_FILE)
    if include_spec:
        spec = skill_dir / SPEC_FILE
        if spec.is_symlink():
            raise EvaluationError(f"skill spec must not be a symlink: {spec}")
        if spec.is_file():
            shutil.copy2(spec, destination / SPEC_FILE)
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
        shutil.copytree(source, destination / name)


def _require_no_symlinks(directory: Path) -> None:
    for root, directories, files in os.walk(directory, followlinks=False):
        for name in (*directories, *files):
            path = Path(root) / name
            if path.is_symlink():
                raise EvaluationError(
                    f"skill runtime resource must not contain a symlink: {path}"
                )


def _write_target_config(workspace: Path, agent_name: str, skill_id: str) -> None:
    try:
        opencode_adapter.write_agent_config(
            workspace,
            agent_name,
            "Isolated skill output evaluation target.",
            _target_permissions(workspace, skill_id),
        )
    except opencode_adapter.OpenCodeError as error:
        raise EvaluationError(str(error)) from error


def write_agent_config(
    directory: Path,
    agent_name: str,
    description: str,
    permissions: list[dict[str, str]],
) -> None:
    """Write the agent definition OpenCode discovers from its working directory."""
    config_path = directory / CONFIG_RELATIVE_PATH
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config = {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "description": description,
                "mode": "primary",
                "permissions": permissions,
            }
        },
    }
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def _target_permissions(
    workspace: Path, skill_id: str
) -> opencode_adapter.PermissionProfile:
    absolute = str(workspace)
    # Internal read/edit resources are location-relative, so "*" covers the
    # workspace; the deny-all baseline blocks paths outside it.
    profile = opencode_adapter.PermissionProfile()
    profile.allow("read", "*")
    profile.allow("read", f"{absolute}/*")
    profile.allow_path("read", workspace, ".opencode/skills/*")
    profile.allow("glob", "*")
    profile.allow("grep", "*")
    profile.allow("edit", "*")
    profile.allow("edit", f"{absolute}/*")
    for path in PROTECTED_EDIT_PATHS:
        profile.deny_path("edit", workspace, path)
    profile.allow("skill", skill_id)
    return profile


def _agent_name() -> str:
    return f"{TARGET_AGENT_PREFIX}-{uuid.uuid4().hex}"
