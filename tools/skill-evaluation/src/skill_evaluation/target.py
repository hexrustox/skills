"""Prepare an isolated target workspace and run an OpenCode agent."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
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
    SKILL_FILE,
    SPEC_FILE,
    EvalCase,
    EvalSuite,
)

TARGET_AGENT_PREFIX = "skill-evaluation-target"
CONFIG_RELATIVE_PATH = Path(".opencode") / "opencode.json"
SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
RUNTIME_DIRECTORIES = ("references", "scripts", "assets", "agents")
WORKSPACE = "workspace"
PROMPT_NAME = "prompt.md"
OUTPUT_NAME = "output.md"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
TERMINATION_GRACE_SECONDS = 1.0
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


@dataclass(frozen=True)
class AgentRun:
    """The captured outcome of one OpenCode process."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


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
) -> AgentRun:
    """Run OpenCode once in a directory and capture its streams.

    When a timeout is configured and expires, send SIGTERM to the process
    group, wait for the grace period, then send SIGKILL.
    """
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
            cwd=directory,
            env={**os.environ, "PWD": str(directory)},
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
            f"could not run OpenCode in {directory}: {error}"
        ) from error

    timed_out = False
    try:
        stdout, stderr = process.communicate(input=prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _signal_process_group(process.pid, signal.SIGTERM)
        try:
            stdout, stderr = process.communicate(timeout=TERMINATION_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            _signal_process_group(process.pid, signal.SIGKILL)
            try:
                stdout, stderr = process.communicate(timeout=TERMINATION_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                # A descendant that escaped the process group can hold the
                # capture pipes open after the direct process is gone.
                if process.stdout is not None:
                    process.stdout.close()
                if process.stderr is not None:
                    process.stderr.close()
                process.wait()
                stdout, stderr = "", ""
    return AgentRun(
        returncode=process.returncode,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
    )


def _signal_process_group(pid: int, number: int) -> None:
    try:
        os.killpg(pid, number)
    except ProcessLookupError:
        pass


def read_opencode_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        completed = subprocess.run(
            ["opencode", "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        raise EvaluationError(f"could not run OpenCode: {error}") from error

    version = completed.stdout.strip() or completed.stderr.strip()
    if completed.returncode != 0:
        detail = f": {version}" if version else ""
        raise EvaluationError(
            f"opencode --version exited with {completed.returncode}{detail}"
        )
    if not version:
        raise EvaluationError("opencode --version printed nothing")
    return version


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
    write_agent_config(
        workspace,
        agent_name,
        "Isolated skill output evaluation target.",
        _target_permissions(workspace, skill_id),
    )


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
