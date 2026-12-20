"""Create isolated OpenCode projects and run one probe in each.

The shared OpenCode adapter owns role preparation, process launch, version
probing, timeout cleanup, agent configuration, and permission-profile
composition; this module owns probe layout, role permission intent, and
artifact writes.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import opencode_adapter
from skill_staging import StagingError, stage_runtime_skill

SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
PROBE_AGENT_PREFIX = "description-trigger-probe"
PROBE_ROLE_DESCRIPTION = "Isolated description-trigger probe."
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
    """One disposable project with the target skill and probe role."""

    directory: Path
    role: opencode_adapter.Role | None
    transcript_path: Path
    stderr_path: Path


def read_opencode_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        return opencode_adapter.read_version()
    except opencode_adapter.OpenCodeError as error:
        raise _translate_adapter_error(error) from error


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
    try:
        directory.mkdir(parents=True)
    except OSError as error:
        raise ProbeError(
            f"could not create probe directory {directory}: {error}"
        ) from error

    probe = Probe(
        directory=directory,
        role=None,
        transcript_path=directory / TRANSCRIPT_NAME,
        stderr_path=directory / STDERR_NAME,
    )

    local_skill = directory / SKILLS_RELATIVE_PATH / skill_id
    try:
        stage_runtime_skill(skill_dir, local_skill)
    except StagingError as error:
        raise ProbeError(str(error), probe) from error
    except OSError as error:
        raise ProbeError(
            f"could not prepare probe directory {directory}: {error}",
            probe,
        ) from error

    try:
        role = opencode_adapter.prepare_role(
            PROBE_AGENT_PREFIX,
            PROBE_ROLE_DESCRIPTION,
            directory,
            probe_profile(skill_id, directory),
        )
    except opencode_adapter.OpenCodeError as error:
        raise _translate_adapter_error(error, probe) from error
    return replace(probe, role=role)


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
) -> opencode_adapter.RoleRun:
    """Run the prepared probe role through the shared OpenCode adapter."""
    role = probe.role
    if role is None:
        raise ProbeError("probe role was not prepared", probe)
    try:
        run = opencode_adapter.run_role(
            role,
            prompt,
            model,
            timeout,
            standalone=standalone,
        )
    except opencode_adapter.OpenCodeError as error:
        raise _translate_adapter_error(error, probe) from error

    try:
        probe.transcript_path.write_text(run.stdout, encoding="utf-8")
        probe.stderr_path.write_text(run.stderr, encoding="utf-8")
    except OSError as error:
        raise ProbeError(
            f"could not retain probe output in {probe.directory}: {error}",
            probe,
        ) from error

    return run


def probe_profile(skill_id: str, directory: Path) -> opencode_adapter.PermissionProfile:
    """Declare the probe role's permission intent from its project directory."""
    profile = opencode_adapter.PermissionProfile(directory)
    profile.allow_skill(skill_id)
    return profile


def _translate_adapter_error(
    error: opencode_adapter.OpenCodeError,
    probe: Probe | None = None,
) -> ProbeError:
    """Translate an adapter failure into the tool's probe error."""
    return ProbeError(str(error), probe)
