"""Command-line entry point for package-skill."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

from skill_staging import SKILL_FILE, StagingError, link_runtime_skill


class UsageError(Exception):
    """Raised when packaging cannot start from the invocation or repository."""


class PackageError(Exception):
    """Raised when a skill package cannot be staged or replaced."""


def main(argv: list[str] | None = None) -> int:
    """Run the command-line interface."""
    parser = argparse.ArgumentParser(
        prog="package-skill",
        description="Package runtime skills as symlinked directories under skills/.",
    )
    parser.add_argument(
        "skill_name",
        metavar="skill-name",
        nargs="?",
        help="Skill directory name under src/ to package (or use --all).",
    )
    parser.add_argument(
        "--all",
        dest="package_all",
        action="store_true",
        help="Package every immediate child directory of src/ containing SKILL.md.",
    )
    arguments = parser.parse_args(argv)
    if (arguments.skill_name is not None) == arguments.package_all:
        parser.error("provide exactly one of skill-name or --all")
    try:
        if arguments.package_all:
            return _package_all()
        destination = package_skill(arguments.skill_name)
    except UsageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except PackageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    root = Path.cwd().resolve()
    _print_packaged(root, arguments.skill_name, destination)
    return 0


def package_skill(skill_name: str) -> Path:
    """Package one skill from src/ into a symlinked directory under skills/."""
    root = _repository_root()
    return _package_skill_from_root(root, skill_name)


def _package_skill_from_root(root: Path, skill_name: str) -> Path:
    source, destination, skills_root = _package_paths(root, skill_name)
    _ensure_skills_root(skills_root)
    _stage_and_replace(source, destination, skill_name)
    return destination


def _package_all() -> int:
    root = _repository_root()
    src_root, _ = _source_root(root)
    skills_root = _skills_root(root)
    skill_names = _discover_skill_names(src_root)
    if not skill_names:
        print("Packaged 0 skills")
        return 0

    try:
        _ensure_skills_root(skills_root)
    except PackageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    failed = False
    containment_failed = False
    for skill_name in skill_names:
        try:
            destination = _package_skill_from_root(root, skill_name)
        except UsageError as error:
            print(f"error: {error}", file=sys.stderr)
            containment_failed = True
            continue
        except PackageError as error:
            print(f"error: {error}", file=sys.stderr)
            failed = True
            continue
        _print_packaged(root, skill_name, destination)

    if containment_failed:
        return 2
    return 1 if failed else 0


def _print_packaged(root: Path, skill_name: str, destination: Path) -> None:
    try:
        display = destination.relative_to(root).as_posix()
    except ValueError:
        display = str(destination)
    print(f"Packaged {skill_name} -> {display}")


def _ensure_skills_root(skills_root: Path) -> None:
    try:
        skills_root.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise PackageError(
            f"could not create destination root {skills_root}: {error}"
        ) from error


def _discover_skill_names(src_root: Path) -> list[str]:
    try:
        entries = list(src_root.iterdir())
    except OSError as error:
        raise UsageError(f"could not read source root {src_root}: {error}") from error
    return sorted(
        entry.name
        for entry in entries
        if entry.is_dir() and (entry / SKILL_FILE).is_file()
    )


def _repository_root() -> Path:
    try:
        root = Path.cwd().resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise UsageError(f"could not resolve repository root: {error}") from error
    if not root.is_dir():
        raise UsageError(f"repository root is not a directory: {root}")
    return root


def _package_paths(root: Path, skill_name: str) -> tuple[Path, Path, Path]:
    _validate_skill_name(skill_name)

    src_root, resolved_src_root = _source_root(root)

    source = src_root / skill_name
    if not source.exists():
        raise UsageError(f"skill source not found: {source}")
    resolved_source = _resolve(source, "skill source")
    if not _is_within(resolved_source, resolved_src_root):
        raise UsageError(f"skill source escapes source root: {source}")
    if not resolved_source.is_dir():
        raise UsageError(f"skill source is not a directory: {source}")

    skills_root = _skills_root(root)
    destination = skills_root / skill_name
    if destination.parent != skills_root:
        raise UsageError(f"destination escapes destination root: {destination}")
    return source, destination, skills_root


def _source_root(root: Path) -> tuple[Path, Path]:
    src_root = root / "src"
    if src_root.is_symlink():
        raise UsageError(f"source root must not be a symlink: {src_root}")
    if not src_root.is_dir():
        raise UsageError(f"source root not found: {src_root}")
    resolved_src_root = _resolve(src_root, "source root")
    if not _is_within(resolved_src_root, root):
        raise UsageError(f"source root escapes repository root: {src_root}")
    return src_root, resolved_src_root


def _skills_root(root: Path) -> Path:
    skills_root = root / "skills"
    if os.path.lexists(skills_root):
        if skills_root.is_symlink():
            raise UsageError(f"destination root must not be a symlink: {skills_root}")
        resolved_skills_root = _resolve(skills_root, "destination root")
        if not _is_within(resolved_skills_root, root):
            raise UsageError(f"destination root escapes repository root: {skills_root}")
        if not resolved_skills_root.is_dir():
            raise UsageError(f"destination root is not a directory: {skills_root}")
    return skills_root


def _validate_skill_name(skill_name: str) -> None:
    separators = {"/", "\\", os.sep}
    if os.altsep:
        separators.add(os.altsep)
    if (
        not skill_name
        or skill_name in {".", ".."}
        or "\0" in skill_name
        or Path(skill_name).is_absolute()
        or any(separator in skill_name for separator in separators)
    ):
        raise UsageError(f"skill name must be one directory segment: {skill_name!r}")


def _resolve(path: Path, label: str) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError) as error:
        raise UsageError(f"could not resolve {label} {path}: {error}") from error


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _stage_and_replace(source: Path, destination: Path, skill_name: str) -> None:
    skills_root = destination.parent
    staging = _unique_sibling(skills_root, skill_name, "stage")
    try:
        link_runtime_skill(source, staging)
    except (OSError, StagingError) as error:
        _discard(staging)
        raise PackageError(f"could not stage skill {skill_name}: {error}") from error

    backup: Path | None = None
    if os.path.lexists(destination):
        try:
            backup = _unique_sibling(skills_root, skill_name, "old")
        except PackageError:
            _discard(staging)
            raise
        try:
            os.rename(destination, backup)
        except OSError as error:
            _discard(staging)
            raise PackageError(
                f"could not replace package {destination}: {error}"
            ) from error

    try:
        os.replace(staging, destination)
    except OSError as error:
        rollback_error: OSError | None = None
        if backup is not None:
            try:
                os.replace(backup, destination)
            except OSError as restore_error:
                rollback_error = restore_error
        _discard(staging)
        if rollback_error is not None:
            raise PackageError(
                f"could not replace package {destination}: {error}; "
                f"could not restore previous package: {rollback_error}"
            ) from error
        raise PackageError(
            f"could not replace package {destination}: {error}"
        ) from error

    if backup is not None:
        _discard(backup)


def _unique_sibling(parent: Path, skill_name: str, purpose: str) -> Path:
    try:
        path = Path(tempfile.mkdtemp(prefix=f".{skill_name}.{purpose}-", dir=parent))
    except OSError as error:
        raise PackageError(
            f"could not create temporary path in {parent}: {error}"
        ) from error
    try:
        path.rmdir()
    except OSError as error:
        _discard(path)
        raise PackageError(
            f"could not prepare temporary path {path}: {error}"
        ) from error
    return path


def _discard(path: Path) -> None:
    if not os.path.lexists(path):
        return
    try:
        _remove_entry(path)
    except OSError:
        pass


def _remove_entry(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)
