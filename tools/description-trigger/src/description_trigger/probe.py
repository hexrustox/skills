"""Create isolated OpenCode projects and run one probe in each.

The shared OpenCode adapter owns role preparation, process launch, version
reading, timeout cleanup, role configuration, and permission-profile
composition; the shared repeat planner owns repeat directory names; this module
owns probe preparation, role permission intent, and artifact writes.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

import opencode_adapter
from skill_repeats import PlannedRepeat
from skill_staging import StagingError, stage_runtime_skill

from description_trigger.cases import Competitor

SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
PROBE_ROLE_PREFIX = "description-trigger-probe"
PROBE_ROLE_DESCRIPTION = "Isolated description-trigger probe."
PROBE_ROOT_ENV = "DESCRIPTION_TRIGGER_PROBE_ROOT"
RUN_PREFIX = "run-"
COMPETITOR_BODY = "Follow the user's request.\n"


class ProbeError(Exception):
    """Raised when a probe cannot be prepared or launched."""

    def __init__(self, message: str, probe: Probe | None = None) -> None:
        super().__init__(message)
        self.probe = probe


@dataclass(frozen=True)
class Probe:
    """One disposable project with the target skill, competitors, and probe role."""

    directory: Path
    role: opencode_adapter.Role | None
    transcript_path: Path
    stderr_path: Path


def create_run_root() -> Path:
    """Create the shared directory for one evaluation invocation."""
    override = os.environ.get(PROBE_ROOT_ENV)
    root = Path(override) if override is not None else Path(tempfile.gettempdir())
    try:
        root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=root))
    except OSError as error:
        raise ProbeError(
            f"could not create a run directory in {root}: {error}"
        ) from error


def create_probe(
    skill_dir: Path,
    skill_id: str,
    run_root: Path,
    planned: PlannedRepeat,
    competitors: tuple[Competitor, ...] = (),
) -> Probe:
    """Create a fresh project for one planned repeat."""
    directory = run_root / planned.directory_name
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

    _validate_competitor_identities(skill_id, competitors, probe)
    try:
        for competitor in competitors:
            _write_competitor_skill(
                directory / SKILLS_RELATIVE_PATH / competitor.identifier,
                competitor,
            )
    except OSError as error:
        raise ProbeError(
            f"could not prepare probe directory {directory}: {error}",
            probe,
        ) from error

    competitor_ids = tuple(competitor.identifier for competitor in competitors)
    try:
        role = opencode_adapter.prepare_role(
            PROBE_ROLE_PREFIX,
            PROBE_ROLE_DESCRIPTION,
            directory,
            probe_profile(skill_id, directory, competitor_ids),
        )
    except opencode_adapter.OpenCodeError as error:
        raise translate_adapter_error(error, probe) from error
    return replace(probe, role=role)


def _validate_competitor_identities(
    skill_id: str,
    competitors: tuple[Competitor, ...],
    probe: Probe,
) -> None:
    seen: set[str] = set()
    for competitor in competitors:
        identifier = competitor.identifier
        if identifier == skill_id:
            raise ProbeError(
                f"competitor {identifier!r} conflicts with target skill {skill_id!r}",
                probe,
            )
        if identifier in seen:
            raise ProbeError(f"duplicate competitor {identifier!r}", probe)
        seen.add(identifier)


def _write_competitor_skill(directory: Path, competitor: Competitor) -> None:
    description = json.dumps(competitor.description, ensure_ascii=False)
    manifest = (
        "---\n"
        f"name: {competitor.identifier}\n"
        f"description: {description}\n"
        "---\n\n"
        f"{COMPETITOR_BODY}"
    )
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(manifest, encoding="utf-8")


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
        raise translate_adapter_error(error, probe) from error

    try:
        probe.transcript_path.write_text(run.stdout, encoding="utf-8")
        probe.stderr_path.write_text(run.stderr, encoding="utf-8")
    except OSError as error:
        raise ProbeError(
            f"could not retain probe output in {probe.directory}: {error}",
            probe,
        ) from error

    return run


def probe_profile(
    skill_id: str,
    directory: Path,
    competitor_ids: Iterable[str] = (),
) -> opencode_adapter.PermissionProfile:
    """Declare the probe role's permission intent from its project directory."""
    profile = opencode_adapter.PermissionProfile(directory)
    profile.allow_skill(skill_id)
    for competitor_id in competitor_ids:
        profile.allow_skill(competitor_id)
    return profile


def translate_adapter_error(
    error: opencode_adapter.OpenCodeError,
    probe: Probe | None = None,
) -> ProbeError:
    """Translate an adapter failure into the tool's probe error."""
    return ProbeError(str(error), probe)
