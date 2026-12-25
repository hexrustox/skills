"""Behavior tests for the package-skill CLI."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import pytest

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


def test_help_documents_the_skill_name_and_all_option(
    run_package_cli: CliRunner,
) -> None:
    result = run_package_cli("--help")

    assert result.returncode == 0, result.stderr
    assert "usage: package-skill" in result.stdout
    assert "skill-name" in result.stdout
    assert "--all" in result.stdout


def test_packages_one_skill_as_self_contained_copied_tree(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    populate_runtime: Callable[[Path], None],
) -> None:
    populate_runtime(source)
    nested = source / "references" / "nested" / "deep.md"
    nested.parent.mkdir()
    nested.write_text("deep\n", encoding="utf-8")
    assert not (root / "skills").exists()

    result = run_package_cli("my-skill")

    assert result.returncode == 0, result.stderr
    assert "my-skill" in result.stdout
    assert result.stderr == ""
    package = root / "skills" / "my-skill"
    assert package.is_dir()
    assert not package.is_symlink()
    assert sorted(entry.name for entry in package.iterdir()) == [
        "SKILL.md",
        "references",
        "scripts",
    ]
    assert (package / "SKILL.md").is_file()
    assert not (package / "SKILL.md").is_symlink()
    for name in ("references", "scripts"):
        copied = package / name
        assert copied.is_dir()
        assert not copied.is_symlink()
    copied_files = (
        package / "SKILL.md",
        package / "references" / "guide.md",
        package / "references" / "nested" / "deep.md",
        package / "scripts" / "run.sh",
    )
    for path in copied_files:
        assert path.is_file()
        assert not path.is_symlink()
    assert not (package / "SPEC.md").exists()
    assert not (package / "tests").exists()
    assert not (package / "notes.txt").exists()
    assert not (package / "unknown").exists()
    assert (package / "SKILL.md").read_text(encoding="utf-8") == "manifest\n"
    assert (package / "references" / "guide.md").read_text(
        encoding="utf-8"
    ) == "guide\n"
    assert (package / "references" / "nested" / "deep.md").read_text(
        encoding="utf-8"
    ) == "deep\n"
    assert (package / "scripts" / "run.sh").read_text(encoding="utf-8") == "#!/bin/sh\n"

    (source / "references" / "guide.md").write_text("updated\n", encoding="utf-8")
    assert (package / "references" / "guide.md").read_text(
        encoding="utf-8"
    ) == "guide\n"

    result = run_package_cli("my-skill")

    assert result.returncode == 0, result.stderr
    assert (package / "references" / "guide.md").read_text(
        encoding="utf-8"
    ) == "updated\n"


def test_repackaging_replaces_stale_copies_and_adds_new_runtime_entries(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    (source / "references").mkdir()
    (source / "scripts").mkdir()
    assert run_package_cli("my-skill").returncode == 0

    shutil.rmtree(source / "scripts")
    (source / "assets").mkdir()
    result = run_package_cli("my-skill")

    assert result.returncode == 0, result.stderr
    package = root / "skills" / "my-skill"
    assert sorted(entry.name for entry in package.iterdir()) == [
        "SKILL.md",
        "assets",
        "references",
    ]
    assert not os.path.lexists(package / "scripts")


def test_replaces_existing_package_directory_wholesale(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    populate_runtime: Callable[[Path], None],
) -> None:
    populate_runtime(source)
    package = root / "skills" / "my-skill"
    package.mkdir(parents=True)
    (package / "stale.txt").write_text("stale\n", encoding="utf-8")
    (package / "old").mkdir()

    result = run_package_cli("my-skill")

    assert result.returncode == 0, result.stderr
    assert sorted(entry.name for entry in package.iterdir()) == [
        "SKILL.md",
        "references",
        "scripts",
    ]
    assert sorted(entry.name for entry in (root / "skills").iterdir()) == ["my-skill"]


def test_replaces_destination_symlink_without_touching_its_target(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    target = root / "target"
    target.mkdir()
    (target / "sentinel.txt").write_text("keep\n", encoding="utf-8")
    skills = root / "skills"
    skills.mkdir()
    os.symlink(target, skills / "my-skill")

    result = run_package_cli("my-skill")

    assert result.returncode == 0, result.stderr
    package = skills / "my-skill"
    assert package.is_dir()
    assert not package.is_symlink()
    assert sorted(entry.name for entry in target.iterdir()) == ["sentinel.txt"]
    assert (target / "sentinel.txt").read_text(encoding="utf-8") == "keep\n"
    assert sorted(entry.name for entry in package.iterdir()) == ["SKILL.md"]


def test_staging_failure_keeps_old_package_and_exits_one(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    assert run_package_cli("my-skill").returncode == 0
    package = root / "skills" / "my-skill"
    old_entries = sorted(entry.name for entry in package.iterdir())
    real_manifest = source / "real-manifest.md"
    (source / "SKILL.md").rename(real_manifest)
    os.symlink(real_manifest, source / "SKILL.md")

    result = run_package_cli("my-skill")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("error:"), result.stderr
    assert sorted(entry.name for entry in package.iterdir()) == old_entries
    assert sorted(entry.name for entry in (root / "skills").iterdir()) == ["my-skill"]


def test_missing_manifest_is_a_staging_failure(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    (source / "SKILL.md").unlink()

    result = run_package_cli("my-skill")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("error:"), result.stderr
    assert list((root / "skills").iterdir()) == []


def test_non_directory_runtime_resource_is_a_staging_failure(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    (source / "references").write_text("not a dir\n", encoding="utf-8")

    result = run_package_cli("my-skill")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("error:"), result.stderr
    assert list((root / "skills").iterdir()) == []


def test_packaging_does_not_validate_skill_contents_or_name_format(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    odd_source = root / "src" / "Odd_Name"
    odd_source.mkdir()
    (odd_source / "SKILL.md").write_text("not frontmatter\n", encoding="utf-8")

    result = run_package_cli("Odd_Name")

    assert result.returncode == 0, result.stderr
    package = root / "skills" / "Odd_Name"
    assert package.is_dir()
    assert (package / "SKILL.md").read_text(encoding="utf-8") == "not frontmatter\n"


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param((), id="no-arguments"),
        pytest.param(("my-skill", "extra"), id="extra-argument"),
        pytest.param(("--all", "my-skill"), id="all-and-skill-name"),
        pytest.param(("my-skill", "--all"), id="skill-name-and-all"),
    ],
)
def test_invocation_errors_exit_two(
    run_package_cli: CliRunner,
    root: Path,
    arguments: tuple[str, ...],
) -> None:
    result = run_package_cli(*arguments)
    assert result.returncode == 2
    assert "usage: package-skill" in result.stderr
    assert not (root / "skills").exists()


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("", id="empty"),
        pytest.param(".", id="dot"),
        pytest.param("..", id="dot-dot"),
        pytest.param("../escape", id="parent-escape"),
        pytest.param("a/b", id="slash"),
        pytest.param("a\\b", id="backslash"),
        pytest.param(None, id="absolute"),
    ],
)
def test_invalid_skill_names_exit_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    name: str | None,
) -> None:
    candidate = str(source) if name is None else name
    result = run_package_cli(candidate)
    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert not (root / "skills").exists()


def test_missing_source_root_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    shutil.rmtree(root / "src")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert not (root / "skills").exists()


def test_missing_skill_source_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    result = run_package_cli("missing-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert not (root / "skills").exists()


def test_source_root_symlink_escape_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    outside_skill: Path,
) -> None:
    shutil.rmtree(root / "src")
    os.symlink(outside_skill.parent, root / "src")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert not (root / "skills").exists()


def test_source_root_symlink_inside_repository_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    shutil.rmtree(root / "src")
    other = root / "other"
    other.mkdir()
    other_source = other / "my-skill"
    other_source.mkdir()
    (other_source / "SKILL.md").write_text("manifest\n", encoding="utf-8")
    os.symlink(other, root / "src")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert not (root / "skills").exists()


def test_source_skill_symlink_escape_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    outside_skill: Path,
) -> None:
    shutil.rmtree(source)
    os.symlink(outside_skill, root / "src" / "my-skill")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert not (root / "skills").exists()


def test_destination_root_symlink_escape_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    outside_directory: Path,
) -> None:
    os.symlink(outside_directory, root / "skills")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert list(outside_directory.iterdir()) == []


def test_destination_root_symlink_inside_repository_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    os.symlink(root / "src", root / "skills")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr
    assert (source / "SKILL.md").is_file()
    assert not (source / "skills").exists()


def test_destination_root_file_exits_two(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    (root / "skills").write_text("not a dir\n", encoding="utf-8")

    result = run_package_cli("my-skill")

    assert result.returncode == 2
    assert result.stderr.startswith("error:"), result.stderr


def test_all_packages_discovered_skills_in_sorted_order(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    for name in ("zeta-skill", "alpha-skill"):
        skill_source = root / "src" / name
        skill_source.mkdir()
        (skill_source / "SKILL.md").write_text("manifest\n", encoding="utf-8")
    ignored = root / "src" / "not-a-skill"
    ignored.mkdir()
    (ignored / "notes.txt").write_text("notes\n", encoding="utf-8")
    (root / "src" / "README.txt").write_text("loose\n", encoding="utf-8")

    result = run_package_cli("--all")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    skills = root / "skills"
    assert sorted(entry.name for entry in skills.iterdir()) == [
        "alpha-skill",
        "my-skill",
        "zeta-skill",
    ]
    assert result.stdout.splitlines() == [
        "Packaged alpha-skill -> skills/alpha-skill",
        "Packaged my-skill -> skills/my-skill",
        "Packaged zeta-skill -> skills/zeta-skill",
    ]
    for name in ("alpha-skill", "my-skill", "zeta-skill"):
        package = skills / name
        manifest = package / "SKILL.md"
        assert package.is_dir()
        assert not package.is_symlink()
        assert manifest.is_file()
        assert not manifest.is_symlink()


def test_all_with_no_skills_is_a_zero_package_noop(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    shutil.rmtree(source)
    (root / "src" / "not-a-skill").mkdir()

    result = run_package_cli("--all")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout == "Packaged 0 skills\n"
    assert not (root / "skills").exists()


def test_all_with_no_skills_ignores_destination_root_errors(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    shutil.rmtree(source)
    (root / "skills").write_text("not a dir\n", encoding="utf-8")

    result = run_package_cli("--all")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout == "Packaged 0 skills\n"
    assert (root / "skills").read_text(encoding="utf-8") == "not a dir\n"


def test_all_continues_after_a_containment_failure_and_exits_one(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
    outside_skill: Path,
) -> None:
    os.symlink(outside_skill, root / "src" / "a-escape")
    good = root / "src" / "z-good"
    good.mkdir()
    (good / "SKILL.md").write_text("manifest\n", encoding="utf-8")

    result = run_package_cli("--all")

    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "Packaged my-skill -> skills/my-skill",
        "Packaged z-good -> skills/z-good",
    ]
    assert result.stderr.startswith("error:"), result.stderr
    assert "a-escape" in result.stderr
    skills = root / "skills"
    assert sorted(entry.name for entry in skills.iterdir()) == ["my-skill", "z-good"]


def test_all_continues_after_a_failure_and_exits_one(
    run_package_cli: CliRunner,
    root: Path,
    source: Path,
) -> None:
    broken = root / "src" / "a-broken"
    broken.mkdir()
    real_manifest = broken / "real-manifest.md"
    real_manifest.write_text("manifest\n", encoding="utf-8")
    os.symlink(real_manifest, broken / "SKILL.md")
    good = root / "src" / "z-good"
    good.mkdir()
    (good / "SKILL.md").write_text("manifest\n", encoding="utf-8")

    result = run_package_cli("--all")

    assert result.returncode == 1
    assert result.stdout.splitlines() == [
        "Packaged my-skill -> skills/my-skill",
        "Packaged z-good -> skills/z-good",
    ]
    assert result.stderr.startswith("error:"), result.stderr
    assert "a-broken" in result.stderr
    skills = root / "skills"
    assert sorted(entry.name for entry in skills.iterdir()) == ["my-skill", "z-good"]


def test_replacement_failure_rolls_back_and_exits_one(
    run_package_cli_in_process: CliRunner,
    root: Path,
    source: Path,
) -> None:
    assert run_package_cli_in_process("my-skill").returncode == 0
    package = root / "skills" / "my-skill"
    (package / "old-marker.txt").write_text("old\n", encoding="utf-8")
    (source / "assets").mkdir()
    real_replace = os.replace
    calls = 0

    def fail_first_replace(
        source: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        destination: str | bytes | os.PathLike[str] | os.PathLike[bytes],
    ) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("swap failed")
        real_replace(source, destination)

    with mock.patch("package_skill.cli.os.replace", side_effect=fail_first_replace):
        result = run_package_cli_in_process("my-skill")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("error:"), result.stderr
    assert (package / "old-marker.txt").is_file()
    assert not os.path.lexists(package / "assets")
    assert sorted(entry.name for entry in (root / "skills").iterdir()) == ["my-skill"]


def test_staging_allocation_failure_is_reported(
    run_package_cli_in_process: CliRunner,
    source: Path,
) -> None:
    with mock.patch(
        "package_skill.cli.tempfile.mkdtemp", side_effect=OSError("no temp")
    ):
        result = run_package_cli_in_process("my-skill")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("error:"), result.stderr


def test_backup_allocation_failure_keeps_old_package(
    run_package_cli_in_process: CliRunner,
    root: Path,
    source: Path,
) -> None:
    assert run_package_cli_in_process("my-skill").returncode == 0
    package = root / "skills" / "my-skill"
    old_entries = sorted(entry.name for entry in package.iterdir())
    real_mkdtemp = tempfile.mkdtemp
    calls = 0

    def fail_second_mkdtemp(*, prefix: str, dir: Path) -> str:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("no backup")
        return real_mkdtemp(prefix=prefix, dir=dir)

    with mock.patch(
        "package_skill.cli.tempfile.mkdtemp", side_effect=fail_second_mkdtemp
    ):
        result = run_package_cli_in_process("my-skill")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("error:"), result.stderr
    assert sorted(entry.name for entry in package.iterdir()) == old_entries
    assert sorted(entry.name for entry in (root / "skills").iterdir()) == ["my-skill"]
