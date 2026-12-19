"""Own the on-disk layout of one output-eval run."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

RESERVED_DESTINATIONS = frozenset(
    {"opencode.json", "opencode.jsonc", "AGENTS.md", "CLAUDE.md"}
)
RESERVED_DIRECTORY = ".opencode"
HARNESS_DIRECTORY = ".harness"
HARNESS_SKILL_DIRECTORY = Path(HARNESS_DIRECTORY) / "skill"
WORKSPACE_DIRECTORY = "workspace"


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


def is_reserved_harness_path(destination: str) -> bool:
    """Return whether a workspace destination collides with harness state."""
    if destination in RESERVED_DESTINATIONS:
        return True
    return destination == RESERVED_DIRECTORY or destination.startswith(
        f"{RESERVED_DIRECTORY}/"
    )


@dataclass(frozen=True)
class CaseLayout:
    """One case's directory, workspace, and artifact locations."""

    case_id: str
    directory: Path
    workspace: Path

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
        return self.harness_directory / "skill" / self.skill_id

    def case(self, case_id: str) -> CaseLayout:
        """Return the layout view for one case ID."""
        directory = self.run_root / case_id
        return CaseLayout(
            case_id=case_id,
            directory=directory,
            workspace=directory / WORKSPACE_DIRECTORY,
        )

    def read(self, artifact: Artifact, case_id: str | None = None) -> str:
        """Read a run-root or case artifact, preserving ordinary file errors."""
        return _read_text(_artifact_path(self.run_root, artifact, case_id))

    def write(
        self,
        artifact: Artifact,
        content: str,
        case_id: str | None = None,
    ) -> None:
        """Write a run-root or case artifact, preserving ordinary file errors."""
        _write_text(_artifact_path(self.run_root, artifact, case_id), content)

    def workspace_digests(self, case_id: str) -> dict[str, str | None]:
        """Return a content digest for every regular file in one workspace."""
        return self.case(case_id).workspace_digests()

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


def _artifact_path(
    run_root: Path,
    artifact: Artifact,
    case_id: str | None,
) -> Path:
    if artifact is Artifact.FEEDBACK:
        if case_id is not None:
            raise ValueError("feedback is a run-level artifact")
        return run_root / artifact.value
    if case_id is None:
        raise ValueError(f"{artifact.name} is a case artifact and requires a case ID")
    return run_root / case_id / artifact.value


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
