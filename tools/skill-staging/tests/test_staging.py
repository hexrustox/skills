"""Tests for shared runtime-skill staging."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from skill_staging import (
    StagingError,
    stage_runtime_skill,
    stage_skill_with_spec,
)

STAGING_OPERATIONS = [
    pytest.param(stage_runtime_skill, id="operation=runtime"),
    pytest.param(stage_skill_with_spec, id="operation=with-spec"),
]


@pytest.fixture
def skill(tmp_path: Path) -> Path:
    skill_dir = tmp_path / "my-skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("manifest\n", encoding="utf-8")
    return skill_dir


@pytest.fixture
def destination(tmp_path: Path) -> Path:
    return tmp_path / "staged" / "my-skill"


def test_runtime_staging_copies_manifest_and_resources(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "agents").mkdir()
    (skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
    (skill / "assets").mkdir()
    (skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
    (skill / "references").mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (skill / "scripts").mkdir()
    (skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")

    stage_runtime_skill(skill, destination)

    staged_files = sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    )
    expected_files = [
        "SKILL.md",
        "agents/helper.md",
        "assets/logo.txt",
        "references/guide.md",
        "scripts/run.sh",
    ]
    assert staged_files == expected_files, (
        f"staged runtime files: expected {expected_files}; actual {staged_files}"
    )
    manifest = (destination / "SKILL.md").read_text(encoding="utf-8")
    assert manifest == "manifest\n", (
        f"staged SKILL.md from manifest: expected 'manifest\\n'; actual {manifest!r}"
    )
    script = (destination / "scripts" / "run.sh").read_text(encoding="utf-8")
    assert script == "#!/bin/sh\n", (
        f"staged scripts/run.sh content: expected '#!/bin/sh\\n'; actual {script!r}"
    )


def test_runtime_staging_preserves_file_modes(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "SKILL.md").chmod(0o640)
    (skill / "references").mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (skill / "references" / "guide.md").chmod(0o600)
    (skill / "scripts").mkdir()
    (skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (skill / "scripts" / "run.sh").chmod(0o755)

    stage_runtime_skill(skill, destination)

    manifest_mode = stat.S_IMODE((destination / "SKILL.md").stat().st_mode)
    assert manifest_mode == 0o640, (
        f"staged SKILL.md mode from 0o640: expected 0o640; actual {manifest_mode:#o}"
    )
    guide_mode = stat.S_IMODE((destination / "references" / "guide.md").stat().st_mode)
    assert guide_mode == 0o600, (
        f"staged references/guide.md mode from 0o600: "
        f"expected 0o600; actual {guide_mode:#o}"
    )
    script_mode = stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode)
    assert script_mode == 0o755, (
        f"staged scripts/run.sh mode from 0o755: "
        f"expected 0o755; actual {script_mode:#o}"
    )


def test_runtime_staging_omits_non_runtime_entries(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (skill / "notes.txt").write_text("loose\n", encoding="utf-8")
    (skill / "tests").mkdir()
    (skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
    (skill / "unknown").mkdir()
    (skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")

    stage_runtime_skill(skill, destination)

    spec = destination / "SPEC.md"
    assert not spec.exists(), (
        f"runtime staging of SPEC.md: expected absent at {spec}; actual present"
    )
    tests = destination / "tests"
    assert not tests.exists(), (
        f"runtime staging of tests/: expected absent at {tests}; actual present"
    )
    notes = destination / "notes.txt"
    assert not notes.exists(), (
        f"runtime staging of notes.txt: expected absent at {notes}; actual present"
    )
    unknown = destination / "unknown"
    assert not unknown.exists(), (
        f"runtime staging of unknown/: expected absent at {unknown}; actual present"
    )


def test_copies_only_the_manifest_when_no_runtime_resources_exist(
    skill: Path,
    destination: Path,
) -> None:
    stage_runtime_skill(skill, destination)

    assert sorted(path.name for path in destination.iterdir()) == ["SKILL.md"]


def test_copies_empty_runtime_resource_directories(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "references").mkdir()
    (skill / "agents").mkdir()

    stage_runtime_skill(skill, destination)

    assert (destination / "references").is_dir()
    assert (destination / "agents").is_dir()
    assert not (destination / "scripts").exists()
    assert not (destination / "assets").exists()


def test_with_spec_staging_copies_manifest_spec_and_resources(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (skill / "agents").mkdir()
    (skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
    (skill / "assets").mkdir()
    (skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
    (skill / "references").mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (skill / "scripts").mkdir()
    (skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")

    stage_skill_with_spec(skill, destination)

    staged_files = sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    )
    expected_files = [
        "SKILL.md",
        "SPEC.md",
        "agents/helper.md",
        "assets/logo.txt",
        "references/guide.md",
        "scripts/run.sh",
    ]
    assert staged_files == expected_files, (
        f"staged with-spec files: expected {expected_files}; actual {staged_files}"
    )
    manifest = (destination / "SKILL.md").read_text(encoding="utf-8")
    assert manifest == "manifest\n", (
        f"staged SKILL.md from manifest: expected 'manifest\\n'; actual {manifest!r}"
    )
    spec = (destination / "SPEC.md").read_text(encoding="utf-8")
    assert spec == "spec\n", (
        f"staged SPEC.md content: expected 'spec\\n'; actual {spec!r}"
    )


def test_with_spec_staging_preserves_file_modes(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (skill / "SPEC.md").chmod(0o600)
    (skill / "scripts").mkdir()
    (skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (skill / "scripts" / "run.sh").chmod(0o755)

    stage_skill_with_spec(skill, destination)

    spec_mode = stat.S_IMODE((destination / "SPEC.md").stat().st_mode)
    assert spec_mode == 0o600, (
        f"staged SPEC.md mode from 0o600: expected 0o600; actual {spec_mode:#o}"
    )
    script_mode = stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode)
    assert script_mode == 0o755, (
        f"staged scripts/run.sh mode from 0o755: "
        f"expected 0o755; actual {script_mode:#o}"
    )


def test_with_spec_staging_omits_non_runtime_entries(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "notes.txt").write_text("loose\n", encoding="utf-8")
    (skill / "tests").mkdir()
    (skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
    (skill / "unknown").mkdir()
    (skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")

    stage_skill_with_spec(skill, destination)

    tests = destination / "tests"
    assert not tests.exists(), (
        f"with-spec staging of tests/: expected absent at {tests}; actual present"
    )
    notes = destination / "notes.txt"
    assert not notes.exists(), (
        f"with-spec staging of notes.txt: expected absent at {notes}; actual present"
    )
    unknown = destination / "unknown"
    assert not unknown.exists(), (
        f"with-spec staging of unknown/: expected absent at {unknown}; actual present"
    )


def test_omits_the_spec_when_absent(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "references").mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")

    stage_skill_with_spec(skill, destination)

    assert sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    ) == ["SKILL.md", "references/guide.md"]


@pytest.mark.parametrize("stage", STAGING_OPERATIONS)
@pytest.mark.parametrize(
    "manifest_state",
    ["missing", "directory"],
    ids=["state=missing", "state=directory"],
)
def test_missing_or_non_regular_manifest_is_rejected_before_creating_destination(
    skill: Path,
    destination: Path,
    stage: Callable[[Path, Path], None],
    manifest_state: str,
) -> None:
    manifest = skill / "SKILL.md"
    manifest.unlink()
    if manifest_state == "directory":
        manifest.mkdir()

    with pytest.raises(StagingError) as raised:
        stage(skill, destination)

    assert str(raised.value) == f"skill manifest must be a regular file: {manifest}"
    assert not destination.exists()


@pytest.mark.parametrize("stage", STAGING_OPERATIONS)
def test_symlinked_manifest_is_rejected(
    skill: Path,
    destination: Path,
    stage: Callable[[Path, Path], None],
) -> None:
    real = skill / "manifest.md"
    (skill / "SKILL.md").rename(real)
    manifest = skill / "SKILL.md"
    os.symlink(real, manifest)

    with pytest.raises(StagingError) as raised:
        stage(skill, destination)

    assert str(raised.value) == f"skill manifest must not be a symlink: {manifest}"


def test_symlinked_spec_is_rejected_by_with_spec_staging(
    skill: Path,
    destination: Path,
) -> None:
    real = skill / "spec-real.md"
    real.write_text("spec\n", encoding="utf-8")
    spec = skill / "SPEC.md"
    os.symlink(real, spec)

    with pytest.raises(StagingError) as raised:
        stage_skill_with_spec(skill, destination)

    assert str(raised.value) == f"skill spec must not be a symlink: {spec}"


@pytest.mark.parametrize("stage", STAGING_OPERATIONS)
def test_symlinked_runtime_resource_is_rejected(
    tmp_path: Path,
    skill: Path,
    destination: Path,
    stage: Callable[[Path, Path], None],
) -> None:
    real = tmp_path / "real-references"
    real.mkdir()
    (real / "guide.md").write_text("guide\n", encoding="utf-8")
    source = skill / "references"
    os.symlink(real, source)

    with pytest.raises(StagingError) as raised:
        stage(skill, destination)

    assert (
        str(raised.value) == f"skill runtime resource must not be a symlink: {source}"
    )


@pytest.mark.parametrize("stage", STAGING_OPERATIONS)
@pytest.mark.parametrize(
    "kind",
    ["file", "directory"],
    ids=["kind=file", "kind=directory"],
)
def test_nested_runtime_symlinks_are_rejected(
    tmp_path: Path,
    skill: Path,
    destination: Path,
    stage: Callable[[Path, Path], None],
    kind: str,
) -> None:
    if kind == "file":
        target = tmp_path / "secret.md"
        target.write_text("secret\n", encoding="utf-8")
    else:
        target = tmp_path / "outside"
        target.mkdir()
        (target / "leak.md").write_text("leak\n", encoding="utf-8")
    references = skill / "references"
    references.mkdir()
    link = references / f"leak-{kind}"
    os.symlink(target, link)

    with pytest.raises(StagingError) as raised:
        stage(skill, destination)

    assert str(raised.value) == (
        f"skill runtime resource must not contain a symlink: {link}"
    )


@pytest.mark.parametrize("stage", STAGING_OPERATIONS)
def test_non_directory_runtime_resource_is_rejected(
    skill: Path,
    destination: Path,
    stage: Callable[[Path, Path], None],
) -> None:
    source = skill / "references"
    source.write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(StagingError) as raised:
        stage(skill, destination)

    assert str(raised.value) == f"skill runtime resource must be a directory: {source}"
