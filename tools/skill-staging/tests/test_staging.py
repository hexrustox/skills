"""Tests for shared runtime-skill staging."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from skill_staging import (
    StagingError,
    link_runtime_skill,
    stage_runtime_skill,
    stage_skill_with_spec,
)

STAGING_OPERATIONS = [
    pytest.param(stage_runtime_skill, id="operation=runtime"),
    pytest.param(stage_skill_with_spec, id="operation=with-spec"),
    pytest.param(link_runtime_skill, id="operation=link"),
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


def populate_skill(skill: Path) -> None:
    (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (skill / "notes.txt").write_text("loose\n", encoding="utf-8")
    (skill / "tests").mkdir()
    (skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
    (skill / "unknown").mkdir()
    (skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
    for name in ("references", "scripts", "assets", "agents"):
        (skill / name).mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
    (skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")


def test_copies_manifest_and_runtime_resources_with_modes_and_exclusions(
    skill: Path,
    destination: Path,
) -> None:
    populate_skill(skill)
    (skill / "SKILL.md").chmod(0o640)
    (skill / "references" / "guide.md").chmod(0o600)
    (skill / "scripts" / "run.sh").chmod(0o755)

    stage_runtime_skill(skill, destination)

    assert sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    ) == [
        "SKILL.md",
        "agents/helper.md",
        "assets/logo.txt",
        "references/guide.md",
        "scripts/run.sh",
    ]
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "manifest\n"
    assert (destination / "scripts" / "run.sh").read_text(
        encoding="utf-8"
    ) == "#!/bin/sh\n"
    assert stat.S_IMODE((destination / "SKILL.md").stat().st_mode) == 0o640
    assert (
        stat.S_IMODE((destination / "references" / "guide.md").stat().st_mode) == 0o600
    )
    assert stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode) == 0o755
    assert not (destination / "SPEC.md").exists()
    assert not (destination / "tests").exists()
    assert not (destination / "notes.txt").exists()
    assert not (destination / "unknown").exists()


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


def test_links_manifest_and_runtime_resources_with_exclusions(
    skill: Path,
    destination: Path,
) -> None:
    populate_skill(skill)

    link_runtime_skill(skill, destination)

    assert destination.is_dir()
    assert not destination.is_symlink()
    assert sorted(path.name for path in destination.iterdir()) == [
        "SKILL.md",
        "agents",
        "assets",
        "references",
        "scripts",
    ]
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "manifest\n"
    assert os.path.samefile(
        destination / "scripts" / "run.sh",
        skill / "scripts" / "run.sh",
    )
    assert not (destination / "SPEC.md").exists()
    assert not (destination / "tests").exists()
    assert not (destination / "notes.txt").exists()
    assert not (destination / "unknown").exists()


@pytest.mark.parametrize(
    "entry",
    ["SKILL.md", "agents", "assets", "references", "scripts"],
    ids=[
        "entry=SKILL.md",
        "entry=agents",
        "entry=assets",
        "entry=references",
        "entry=scripts",
    ],
)
def test_linked_entries_use_relative_symlinks_to_their_sources(
    skill: Path,
    destination: Path,
    entry: str,
) -> None:
    populate_skill(skill)

    link_runtime_skill(skill, destination)

    link = destination / entry
    assert link.is_symlink()
    target = os.readlink(link)
    assert not os.path.isabs(target)
    assert link.resolve() == (skill / entry).resolve()


def test_links_only_the_manifest_when_no_runtime_resources_exist(
    skill: Path,
    destination: Path,
) -> None:
    link_runtime_skill(skill, destination)

    assert sorted(path.name for path in destination.iterdir()) == ["SKILL.md"]
    assert (destination / "SKILL.md").is_symlink()


def test_links_empty_runtime_resource_directories(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "references").mkdir()
    (skill / "agents").mkdir()

    link_runtime_skill(skill, destination)

    assert (destination / "references").is_symlink()
    assert (destination / "agents").is_symlink()
    assert not (destination / "scripts").exists()
    assert not (destination / "assets").exists()


def test_links_resolve_when_destination_has_a_symlinked_ancestor(
    tmp_path: Path,
    skill: Path,
) -> None:
    real_parent = tmp_path / "real" / "deep" / "nested"
    real_parent.mkdir(parents=True)
    alias = tmp_path / "alias"
    os.symlink(real_parent, alias)
    destination = alias / "my-skill"

    link_runtime_skill(skill, destination)

    assert (destination / "SKILL.md").resolve() == (skill / "SKILL.md").resolve()
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "manifest\n"


def test_copies_runtime_skill_plus_spec_and_excludes_non_runtime_entries(
    skill: Path,
    destination: Path,
) -> None:
    (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (skill / "SPEC.md").chmod(0o600)
    (skill / "notes.txt").write_text("loose\n", encoding="utf-8")
    (skill / "tests").mkdir()
    (skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
    (skill / "unknown").mkdir()
    (skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
    (skill / "references").mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    script = skill / "scripts"
    script.mkdir()
    run = script / "run.sh"
    run.write_text("#!/bin/sh\n", encoding="utf-8")
    run.chmod(0o755)
    (skill / "assets").mkdir()
    (skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
    (skill / "agents").mkdir()
    (skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")

    stage_skill_with_spec(skill, destination)

    assert sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    ) == [
        "SKILL.md",
        "SPEC.md",
        "agents/helper.md",
        "assets/logo.txt",
        "references/guide.md",
        "scripts/run.sh",
    ]
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "manifest\n"
    assert (destination / "SPEC.md").read_text(encoding="utf-8") == "spec\n"
    assert stat.S_IMODE((destination / "SPEC.md").stat().st_mode) == 0o600
    assert stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode) == 0o755
    assert not (destination / "tests").exists()
    assert not (destination / "notes.txt").exists()
    assert not (destination / "unknown").exists()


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


def test_missing_manifest_is_rejected_by_link_staging(
    skill: Path,
    destination: Path,
) -> None:
    manifest = skill / "SKILL.md"
    manifest.unlink()

    with pytest.raises(StagingError) as raised:
        link_runtime_skill(skill, destination)

    assert str(raised.value) == f"skill manifest must be a regular file: {manifest}"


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
