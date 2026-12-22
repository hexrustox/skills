"""Stage runtime skill files and resources safely."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

SKILL_FILE = "SKILL.md"
SPEC_FILE = "SPEC.md"
RUNTIME_DIRECTORIES = ("references", "scripts", "assets", "agents")


class StagingError(Exception):
    """Raised when a skill's runtime resources cannot be staged safely."""


def stage_runtime_skill(skill_dir: Path, destination: Path) -> None:
    """Stage a skill's manifest and runtime resources without its spec."""
    _stage(skill_dir, destination, include_spec=False)


def stage_skill_with_spec(skill_dir: Path, destination: Path) -> None:
    """Stage a skill's manifest and runtime resources plus its spec if present."""
    _stage(skill_dir, destination, include_spec=True)


def link_runtime_skill(skill_dir: Path, destination: Path) -> None:
    """Link a skill's manifest and runtime resources into a real directory."""
    manifest = _manifest(skill_dir)
    if not manifest.is_file():
        raise StagingError(f"skill manifest must be a regular file: {manifest}")
    runtime_sources = _runtime_sources(skill_dir)
    destination.mkdir(parents=True)
    _link_relative(manifest, destination / SKILL_FILE)
    for source in runtime_sources:
        _link_relative(source, destination / source.name)


def _stage(skill_dir: Path, destination: Path, *, include_spec: bool) -> None:
    destination.mkdir(parents=True)
    manifest = _manifest(skill_dir)
    shutil.copy2(manifest, destination / SKILL_FILE)
    if include_spec:
        spec = skill_dir / SPEC_FILE
        if spec.is_symlink():
            raise StagingError(f"skill spec must not be a symlink: {spec}")
        if spec.is_file():
            shutil.copy2(spec, destination / SPEC_FILE)
    for source in _runtime_sources(skill_dir):
        shutil.copytree(source, destination / source.name)


def _manifest(skill_dir: Path) -> Path:
    manifest = skill_dir / SKILL_FILE
    if manifest.is_symlink():
        raise StagingError(f"skill manifest must not be a symlink: {manifest}")
    return manifest


def _runtime_sources(skill_dir: Path) -> list[Path]:
    sources = []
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
        sources.append(source)
    return sources


def _link_relative(source: Path, link: Path) -> None:
    os.symlink(os.path.relpath(source, link.parent), link)


def _require_no_symlinks(directory: Path) -> None:
    for root, directories, files in os.walk(directory, followlinks=False):
        for name in (*directories, *files):
            path = Path(root) / name
            if path.is_symlink():
                raise StagingError(
                    f"skill runtime resource must not contain a symlink: {path}"
                )


__all__ = [
    "RUNTIME_DIRECTORIES",
    "SKILL_FILE",
    "SPEC_FILE",
    "StagingError",
    "link_runtime_skill",
    "stage_runtime_skill",
    "stage_skill_with_spec",
]
