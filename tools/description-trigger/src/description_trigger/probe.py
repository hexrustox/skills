"""Create isolated OpenCode projects and run one probe in each.

The shared OpenCode process adapter owns process launch, version probing, and
timeout cleanup; this module owns probe layout, config, and artifact writes.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import opencode_process

CONFIG_RELATIVE_PATH = Path(".opencode") / "opencode.json"
SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
PROBE_AGENT_PREFIX = "description-trigger-probe"
PROBE_ROOT = Path("/tmp") / "skill-description-trigger"
PROBE_ROOT_ENV = "DESCRIPTION_TRIGGER_PROBE_ROOT"
RUN_PREFIX = "run-"


class ProbeError(Exception):
    """Raised when a probe cannot be prepared or launched."""

    def __init__(self, message: str, probe: Probe | None = None) -> None:
        super().__init__(message)
        self.probe = probe


@dataclass(frozen=True)
class Probe:
    """One disposable project with the target skill and probe agent."""

    directory: Path
    agent_name: str
    config_path: Path
    transcript_path: Path
    stderr_path: Path


def read_opencode_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        return opencode_process.read_version()
    except opencode_process.OpenCodeError as error:
        raise ProbeError(str(error)) from error


def create_run_root() -> Path:
    """Create the shared directory for one evaluation invocation."""
    root = Path(os.environ.get(PROBE_ROOT_ENV, str(PROBE_ROOT)))
    try:
        root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=root))
    except OSError as error:
        raise ProbeError(
            f"could not create a run directory in {root}: {error}"
        ) from error


def create_probe(skill_dir: Path, skill_id: str, directory: Path) -> Probe:
    """Create a fresh project containing only the target skill."""
    agent_name = f"{PROBE_AGENT_PREFIX}-{uuid.uuid4().hex}"
    try:
        directory.mkdir(parents=True)
    except OSError as error:
        raise ProbeError(
            f"could not create probe directory {directory}: {error}"
        ) from error

    probe = Probe(
        directory=directory,
        agent_name=agent_name,
        config_path=directory / CONFIG_RELATIVE_PATH,
        transcript_path=directory / TRANSCRIPT_NAME,
        stderr_path=directory / STDERR_NAME,
    )

    local_skill = directory / SKILLS_RELATIVE_PATH / skill_id
    try:
        local_skill.parent.mkdir(parents=True)
        shutil.copytree(skill_dir, local_skill)
        probe.config_path.write_text(
            json.dumps(_probe_config(agent_name, skill_id), indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as error:
        raise ProbeError(
            f"could not prepare probe directory {directory}: {error}",
            probe,
        ) from error
    return probe


def remove_probe(probe: Probe) -> bool:
    """Delete a probe directory and report whether it is gone."""
    try:
        shutil.rmtree(probe.directory)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def run_probe(
    probe: Probe,
    prompt: str,
    model: str,
    timeout: float | None,
    standalone: bool = False,
) -> opencode_process.ProcessRun:
    """Run OpenCode once through the shared process adapter and retain output."""
    try:
        run = opencode_process.run(
            probe.directory,
            probe.agent_name,
            model,
            prompt,
            timeout,
            standalone=standalone,
        )
    except opencode_process.OpenCodeError as error:
        raise ProbeError(str(error), probe) from error

    try:
        probe.transcript_path.write_text(run.stdout, encoding="utf-8")
        probe.stderr_path.write_text(run.stderr, encoding="utf-8")
    except OSError as error:
        raise ProbeError(
            f"could not retain probe output in {probe.directory}: {error}",
            probe,
        ) from error

    return run


def _probe_config(agent_name: str, skill_id: str) -> dict[str, object]:
    return {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "description": "Isolated description-trigger probe.",
                "mode": "primary",
                "permissions": [
                    {"action": "*", "resource": "*", "effect": "deny"},
                    {"action": "skill", "resource": skill_id, "effect": "allow"},
                ],
            }
        },
    }
