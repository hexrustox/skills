"""Own the on-disk layout of one output-eval run."""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from output_eval.suite import Fixture

RESERVED_DESTINATIONS = frozenset(
    {"opencode.json", "opencode.jsonc", "AGENTS.md", "CLAUDE.md"}
)
RESERVED_DIRECTORY = ".opencode"
HARNESS_DIRECTORY = ".harness"
HARNESS_SKILL_DIRECTORY = Path(HARNESS_DIRECTORY) / "skill"
WORKSPACE_DIRECTORY = "workspace"
ORIGINAL_WORKSPACE_DIRECTORY = "original"
SKILL_FILE = "SKILL.md"
SPEC_FILE = "SPEC.md"
SKILLS_DIRECTORY = Path(RESERVED_DIRECTORY) / "skills"
RUNTIME_DIRECTORIES = ("references", "scripts", "assets", "agents")


class StagingError(Exception):
    """Raised when a skill's runtime resources cannot be staged safely."""


class Artifact(StrEnum):
    """A logical artifact named by its on-disk filename."""

    PROMPT = "prompt.md"
    ASSERTION = "assertion.json"
    TARGET_TRANSCRIPT = "transcript.jsonl"
    TARGET_STDERR = "stderr.txt"
    OUTPUT = "output.md"
    GRADE = "grade.json"
    GRADER_TRANSCRIPT = "grader-transcript.jsonl"
    GRADER_STDERR = "grader-stderr.txt"
    FEEDBACK = "feedback.md"


def target_edit_protected_paths() -> tuple[str, ...]:
    """Return workspace paths the target role may not edit."""
    return (RESERVED_DIRECTORY, *sorted(RESERVED_DESTINATIONS))


def harness_skill_location(skill_id: str) -> str:
    """Return the run-root-relative location of a skill's harness copy."""
    return (HARNESS_SKILL_DIRECTORY / skill_id).as_posix()


def workspace_harness_path() -> str:
    """Return the workspace path reserved for harness state."""
    return f"{WORKSPACE_DIRECTORY}/{RESERVED_DIRECTORY}"


def grader_hidden_read_paths() -> tuple[str, ...]:
    """Return case paths hidden from the grader role's read scope."""
    return (
        Artifact.TARGET_TRANSCRIPT.value,
        Artifact.TARGET_STDERR.value,
        RESERVED_DIRECTORY,
        workspace_harness_path(),
    )


def feedback_writable_artifact() -> Artifact:
    """Return the advisory artifact the feedback role may write."""
    return Artifact.FEEDBACK


def is_reserved_harness_path(destination: str) -> bool:
    """Return whether a workspace destination collides with harness state."""
    if destination in RESERVED_DESTINATIONS:
        return True
    return destination == RESERVED_DIRECTORY or destination.startswith(
        f"{RESERVED_DIRECTORY}/"
    )


@dataclass(frozen=True)
class CaseLayout:
    """One case's directory, workspace, original workspace, and artifacts."""

    case_id: str
    skill_id: str
    directory: Path
    workspace: Path
    original_workspace: Path

    def create_case_directory(self) -> None:
        """Create the case directory."""
        self.directory.mkdir()

    def create_workspace(self) -> None:
        """Create the case's empty workspace directory."""
        self.workspace.mkdir()

    def stage_fixtures(self, fixtures_dir: Path, fixtures: Iterable[Fixture]) -> None:
        """Copy mapped fixture files into workspace and original, preserving modes."""
        self.original_workspace.mkdir(parents=True, exist_ok=True)
        for fixture in fixtures:
            source = fixtures_dir / fixture.source
            for destination_root in (self.workspace, self.original_workspace):
                destination = destination_root / fixture.destination
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)

    def stage_skill_resources(self, skill_dir: Path) -> None:
        """Stage the target workspace copy of the skill, excluding its SPEC."""
        _stage_skill_resources(
            skill_dir,
            self.workspace / SKILLS_DIRECTORY / self.skill_id,
            include_spec=False,
        )

    def read(self, artifact: Artifact) -> str:
        """Read one case artifact, preserving ordinary file errors."""
        return _read_text(_case_artifact_path(self.directory, artifact))

    def write(self, artifact: Artifact, content: str) -> None:
        """Write one case artifact, preserving ordinary file errors."""
        _write_text(_case_artifact_path(self.directory, artifact), content)

    def workspace_digests(self) -> dict[str, str | None]:
        """Return a content digest for every regular file in the workspace."""
        return _workspace_digests(self.workspace)


@dataclass(frozen=True)
class RunLayout:
    """The run-root layout, harness locations, and per-case views."""

    run_root: Path
    skill_id: str

    @property
    def harness_directory(self) -> Path:
        """Return the run-root harness directory."""
        return self.run_root / HARNESS_DIRECTORY

    @property
    def harness_skill_directory(self) -> Path:
        """Return the run-root harness copy of the evaluated skill."""
        return self.run_root / harness_skill_location(self.skill_id)

    def case(self, case_id: str) -> CaseLayout:
        """Return the layout view for one case ID."""
        directory = self.run_root / case_id
        return CaseLayout(
            case_id=case_id,
            skill_id=self.skill_id,
            directory=directory,
            workspace=directory / WORKSPACE_DIRECTORY,
            original_workspace=directory / ORIGINAL_WORKSPACE_DIRECTORY,
        )

    def stage_harness_skill_resources(self, skill_dir: Path) -> None:
        """Stage the run-root harness copy of the skill, including its SPEC."""
        _stage_skill_resources(
            skill_dir,
            self.harness_skill_directory,
            include_spec=True,
        )

    def read(self, artifact: Artifact) -> str:
        """Read a run-root artifact, preserving ordinary file errors."""
        return _read_text(_run_artifact_path(self.run_root, artifact))

    def write(self, artifact: Artifact, content: str) -> None:
        """Write a run-root artifact, preserving ordinary file errors."""
        _write_text(_run_artifact_path(self.run_root, artifact), content)

    def target_working_directory(self, case_id: str) -> Path:
        """Return the working directory for launching the target role."""
        return self.case(case_id).workspace

    def grader_working_directory(self, case_id: str) -> Path:
        """Return the working directory for launching the grader role."""
        return self.case(case_id).directory

    @property
    def feedback_working_directory(self) -> Path:
        """Return the working directory for launching the feedback role."""
        return self.run_root


def _stage_skill_resources(
    skill_dir: Path,
    destination: Path,
    *,
    include_spec: bool,
) -> None:
    destination.mkdir(parents=True)
    manifest = skill_dir / SKILL_FILE
    if manifest.is_symlink():
        raise StagingError(f"skill manifest must not be a symlink: {manifest}")
    shutil.copy2(manifest, destination / SKILL_FILE)
    if include_spec:
        spec = skill_dir / SPEC_FILE
        if spec.is_symlink():
            raise StagingError(f"skill spec must not be a symlink: {spec}")
        if spec.is_file():
            shutil.copy2(spec, destination / SPEC_FILE)
    for name in RUNTIME_DIRECTORIES:
        source = skill_dir / name
        if source.is_symlink():
            raise StagingError(
                f"skill runtime resource must not be a symlink: {source}"
            )
        if not source.exists():
            continue
        if not source.is_dir():
            raise StagingError(f"skill runtime resource must be a directory: {source}")
        _require_no_symlinks(source)
        shutil.copytree(source, destination / name)


def _require_no_symlinks(directory: Path) -> None:
    for root, directories, files in os.walk(directory, followlinks=False):
        for name in (*directories, *files):
            path = Path(root) / name
            if path.is_symlink():
                raise StagingError(
                    f"skill runtime resource must not contain a symlink: {path}"
                )


def _run_artifact_path(run_root: Path, artifact: Artifact) -> Path:
    if artifact is not Artifact.FEEDBACK:
        raise ValueError(f"{artifact.name} is a case artifact")
    return run_root / artifact.value


def _case_artifact_path(directory: Path, artifact: Artifact) -> Path:
    if artifact is Artifact.FEEDBACK:
        raise ValueError("feedback is a run-level artifact")
    return directory / artifact.value


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def _workspace_digests(workspace: Path) -> dict[str, str | None]:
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
