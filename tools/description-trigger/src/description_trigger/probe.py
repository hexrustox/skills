"""Create isolated OpenCode projects and run one probe in each."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

CONFIG_RELATIVE_PATH = Path(".opencode") / "opencode.json"
SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
PROBE_AGENT_PREFIX = "description-trigger-probe"
PROBE_ROOT = Path("/tmp") / "skill-description-trigger"
PROBE_ROOT_ENV = "DESCRIPTION_TRIGGER_PROBE_ROOT"
RUN_PREFIX = "run-"
TERMINATION_GRACE_SECONDS = 1.0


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


class Termination(StrEnum):
    """How a timed-out probe was stopped."""

    SIGTERM = "SIGTERM"
    SIGKILL = "SIGKILL"


@dataclass(frozen=True)
class ProbeRun:
    """The process outcome used to interpret the transcript."""

    returncode: int
    stdout: str
    termination: Termination | None = None

    @property
    def timed_out(self) -> bool:
        """Whether the probe exceeded its timeout."""
        return self.termination is not None

    def timeout_diagnostic(self, timeout: float) -> str:
        """Describe the timeout and the signals used to stop the probe."""
        diagnostic = f"probe timed out after {timeout:g}s"
        if self.termination is Termination.SIGKILL:
            return (
                f"{diagnostic}; sent SIGTERM, then SIGKILL "
                f"after {TERMINATION_GRACE_SECONDS:g}s"
            )
        if self.termination is Termination.SIGTERM:
            return f"{diagnostic}; sent SIGTERM"
        return diagnostic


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
        raise ProbeError(f"could not run OpenCode: {error}") from error

    version = completed.stdout.strip() or completed.stderr.strip()
    if completed.returncode != 0:
        detail = f": {version}" if version else ""
        raise ProbeError(
            f"opencode --version exited with {completed.returncode}{detail}"
        )
    if not version:
        raise ProbeError("opencode --version printed nothing")
    return version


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
) -> ProbeRun:
    """Run OpenCode once, terminating it if a configured timeout expires."""
    command = [
        "opencode",
        "run",
        "--format",
        "json",
        "--agent",
        probe.agent_name,
        "--model",
        model,
        "--archived",
    ]
    if standalone:
        command.append("--standalone")
    environment = {**os.environ, "PWD": str(probe.directory)}
    try:
        process = subprocess.Popen(
            command,
            cwd=probe.directory,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        raise ProbeError(
            f"could not run OpenCode in {probe.directory}: {error}"
        ) from error

    termination: Termination | None = None
    try:
        stdout, stderr = process.communicate(input=prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        stdout, stderr, termination = _terminate(process)

    try:
        probe.transcript_path.write_text(stdout, encoding="utf-8")
        probe.stderr_path.write_text(stderr, encoding="utf-8")
    except OSError as error:
        raise ProbeError(
            f"could not retain probe output in {probe.directory}: {error}",
            probe,
        ) from error

    return ProbeRun(
        returncode=process.returncode,
        stdout=stdout,
        termination=termination,
    )


def _terminate(
    process: subprocess.Popen[str],
) -> tuple[str, str, Termination]:
    """Stop a hung probe with SIGTERM, escalating to SIGKILL after a grace."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        stdout, stderr = process.communicate(timeout=TERMINATION_GRACE_SECONDS)
        return stdout, stderr, Termination.SIGTERM
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = process.communicate()
        return stdout, stderr, Termination.SIGKILL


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
