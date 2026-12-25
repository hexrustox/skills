"""Behavior tests for the package-skill CLI."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from package_skill_support import run_cli as run_in_process_cli
from package_skill_support import run_installed_cli


class PackageSkillCases(unittest.TestCase):
    __test__ = False

    root: Path
    source: Path

    def run_package_cli(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        raise NotImplementedError

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "src" / "my-skill"
        self.source.mkdir(parents=True)
        (self.source / "SKILL.md").write_text("manifest\n", encoding="utf-8")

    def outside_directory(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def make_outside_skill(self) -> Path:
        outside_skill = self.outside_directory() / "my-skill"
        outside_skill.mkdir()
        (outside_skill / "SKILL.md").write_text("manifest\n", encoding="utf-8")
        return outside_skill

    def populate_runtime(self) -> None:
        (self.source / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (self.source / "notes.txt").write_text("loose\n", encoding="utf-8")
        (self.source / "tests").mkdir()
        (self.source / "tests" / "case.md").write_text("case\n", encoding="utf-8")
        (self.source / "unknown").mkdir()
        (self.source / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
        (self.source / "references").mkdir()
        (self.source / "references" / "guide.md").write_text(
            "guide\n", encoding="utf-8"
        )
        (self.source / "scripts").mkdir()
        (self.source / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")

    def test_help_documents_the_skill_name_and_all_option(self) -> None:
        result = self.run_package_cli("--help")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: package-skill", result.stdout)
        self.assertIn("skill-name", result.stdout)
        self.assertIn("--all", result.stdout)

    def test_packages_one_skill_with_relative_runtime_links(self) -> None:
        self.populate_runtime()
        self.assertFalse((self.root / "skills").exists())

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("my-skill", result.stdout)
        self.assertEqual(result.stderr, "")
        package = self.root / "skills" / "my-skill"
        self.assertTrue(package.is_dir())
        self.assertFalse(package.is_symlink())
        self.assertEqual(
            sorted(entry.name for entry in package.iterdir()),
            ["SKILL.md", "references", "scripts"],
        )
        for name in ("SKILL.md", "references", "scripts"):
            with self.subTest(entry=name):
                link = package / name
                self.assertTrue(link.is_symlink())
                target = os.readlink(link)
                self.assertFalse(os.path.isabs(target))
                self.assertEqual(link.resolve(), (self.source / name).resolve())
        self.assertFalse((package / "SPEC.md").exists())
        self.assertFalse((package / "tests").exists())
        self.assertFalse((package / "notes.txt").exists())
        self.assertFalse((package / "unknown").exists())
        self.assertEqual(
            (package / "references" / "guide.md").read_text(encoding="utf-8"),
            "guide\n",
        )

        (self.source / "references" / "guide.md").write_text(
            "updated\n", encoding="utf-8"
        )
        self.assertEqual(
            (package / "references" / "guide.md").read_text(encoding="utf-8"),
            "updated\n",
        )

    def test_repackaging_replaces_stale_links_and_adds_new_runtime_entries(
        self,
    ) -> None:
        (self.source / "references").mkdir()
        (self.source / "scripts").mkdir()
        self.assertEqual(self.run_package_cli("my-skill").returncode, 0)

        shutil.rmtree(self.source / "scripts")
        (self.source / "assets").mkdir()
        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 0, result.stderr)
        package = self.root / "skills" / "my-skill"
        self.assertEqual(
            sorted(entry.name for entry in package.iterdir()),
            ["SKILL.md", "assets", "references"],
        )
        self.assertFalse(os.path.lexists(package / "scripts"))

    def test_replaces_existing_package_directory_wholesale(self) -> None:
        self.populate_runtime()
        package = self.root / "skills" / "my-skill"
        package.mkdir(parents=True)
        (package / "stale.txt").write_text("stale\n", encoding="utf-8")
        (package / "old").mkdir()

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            sorted(entry.name for entry in package.iterdir()),
            ["SKILL.md", "references", "scripts"],
        )
        self.assertEqual(
            sorted(entry.name for entry in (self.root / "skills").iterdir()),
            ["my-skill"],
        )

    def test_replaces_destination_symlink_without_touching_its_target(self) -> None:
        target = self.root / "target"
        target.mkdir()
        (target / "sentinel.txt").write_text("keep\n", encoding="utf-8")
        skills = self.root / "skills"
        skills.mkdir()
        os.symlink(target, skills / "my-skill")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 0, result.stderr)
        package = skills / "my-skill"
        self.assertTrue(package.is_dir())
        self.assertFalse(package.is_symlink())
        self.assertEqual(
            sorted(entry.name for entry in target.iterdir()), ["sentinel.txt"]
        )
        self.assertEqual(
            (target / "sentinel.txt").read_text(encoding="utf-8"), "keep\n"
        )
        self.assertEqual(
            sorted(entry.name for entry in package.iterdir()), ["SKILL.md"]
        )

    def test_staging_failure_keeps_old_package_and_exits_one(self) -> None:
        self.assertEqual(self.run_package_cli("my-skill").returncode, 0)
        package = self.root / "skills" / "my-skill"
        old_entries = sorted(entry.name for entry in package.iterdir())
        real_manifest = self.source / "real-manifest.md"
        (self.source / "SKILL.md").rename(real_manifest)
        os.symlink(real_manifest, self.source / "SKILL.md")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertEqual(sorted(entry.name for entry in package.iterdir()), old_entries)
        self.assertEqual(
            sorted(entry.name for entry in (self.root / "skills").iterdir()),
            ["my-skill"],
        )

    def test_missing_manifest_is_a_staging_failure(self) -> None:
        (self.source / "SKILL.md").unlink()

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertEqual(list((self.root / "skills").iterdir()), [])

    def test_non_directory_runtime_resource_is_a_staging_failure(self) -> None:
        (self.source / "references").write_text("not a dir\n", encoding="utf-8")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertEqual(list((self.root / "skills").iterdir()), [])

    def test_packaging_does_not_validate_skill_contents_or_name_format(self) -> None:
        source = self.root / "src" / "Odd_Name"
        source.mkdir()
        (source / "SKILL.md").write_text("not frontmatter\n", encoding="utf-8")

        result = self.run_package_cli("Odd_Name")

        self.assertEqual(result.returncode, 0, result.stderr)
        package = self.root / "skills" / "Odd_Name"
        self.assertTrue(package.is_dir())
        self.assertEqual(
            (package / "SKILL.md").read_text(encoding="utf-8"), "not frontmatter\n"
        )

    def test_invocation_errors_exit_two(self) -> None:
        for arguments in (
            (),
            ("my-skill", "extra"),
            ("--all", "my-skill"),
            ("my-skill", "--all"),
        ):
            with self.subTest(arguments=arguments):
                result = self.run_package_cli(*arguments)
                self.assertEqual(result.returncode, 2)
                self.assertIn("usage: package-skill", result.stderr)
                self.assertFalse((self.root / "skills").exists())

    def test_invalid_skill_names_exit_two(self) -> None:
        absolute = str(self.source)
        for name in ("", ".", "..", "../escape", "a/b", "a\\b", absolute):
            with self.subTest(name=name):
                result = self.run_package_cli(name)
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr.startswith("error:"), result.stderr)
                self.assertFalse((self.root / "skills").exists())

    def test_missing_source_root_exits_two(self) -> None:
        shutil.rmtree(self.root / "src")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertFalse((self.root / "skills").exists())

    def test_missing_skill_source_exits_two(self) -> None:
        result = self.run_package_cli("missing-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertFalse((self.root / "skills").exists())

    def test_source_root_symlink_escape_exits_two(self) -> None:
        outside_skill = self.make_outside_skill()
        shutil.rmtree(self.root / "src")
        os.symlink(outside_skill.parent, self.root / "src")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertFalse((self.root / "skills").exists())

    def test_source_root_symlink_inside_repository_exits_two(self) -> None:
        shutil.rmtree(self.root / "src")
        other = self.root / "other"
        other.mkdir()
        source = other / "my-skill"
        source.mkdir()
        (source / "SKILL.md").write_text("manifest\n", encoding="utf-8")
        os.symlink(other, self.root / "src")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertFalse((self.root / "skills").exists())

    def test_source_skill_symlink_escape_exits_two(self) -> None:
        outside_skill = self.make_outside_skill()
        shutil.rmtree(self.source)
        os.symlink(outside_skill, self.root / "src" / "my-skill")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertFalse((self.root / "skills").exists())

    def test_destination_root_symlink_escape_exits_two(self) -> None:
        outside = self.outside_directory()
        os.symlink(outside, self.root / "skills")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertEqual(list(outside.iterdir()), [])

    def test_destination_root_symlink_inside_repository_exits_two(self) -> None:
        os.symlink(self.root / "src", self.root / "skills")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertTrue((self.source / "SKILL.md").is_file())
        self.assertFalse((self.source / "skills").exists())

    def test_destination_root_file_exits_two(self) -> None:
        (self.root / "skills").write_text("not a dir\n", encoding="utf-8")

        result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)

    def test_all_packages_discovered_skills_in_sorted_order(self) -> None:
        for name in ("zeta-skill", "alpha-skill"):
            source = self.root / "src" / name
            source.mkdir()
            (source / "SKILL.md").write_text("manifest\n", encoding="utf-8")
        ignored = self.root / "src" / "not-a-skill"
        ignored.mkdir()
        (ignored / "notes.txt").write_text("notes\n", encoding="utf-8")
        (self.root / "src" / "README.txt").write_text("loose\n", encoding="utf-8")

        result = self.run_package_cli("--all")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        skills = self.root / "skills"
        self.assertEqual(
            sorted(entry.name for entry in skills.iterdir()),
            ["alpha-skill", "my-skill", "zeta-skill"],
        )
        self.assertEqual(
            result.stdout.splitlines(),
            [
                "Packaged alpha-skill -> skills/alpha-skill",
                "Packaged my-skill -> skills/my-skill",
                "Packaged zeta-skill -> skills/zeta-skill",
            ],
        )
        for name in ("alpha-skill", "my-skill", "zeta-skill"):
            with self.subTest(skill=name):
                package = skills / name
                self.assertTrue((package / "SKILL.md").is_symlink())

    def test_all_with_no_skills_is_a_zero_package_noop(self) -> None:
        shutil.rmtree(self.source)
        (self.root / "src" / "not-a-skill").mkdir()

        result = self.run_package_cli("--all")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "Packaged 0 skills\n")
        self.assertFalse((self.root / "skills").exists())

    def test_all_with_no_skills_ignores_destination_root_errors(self) -> None:
        shutil.rmtree(self.source)
        (self.root / "skills").write_text("not a dir\n", encoding="utf-8")

        result = self.run_package_cli("--all")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "Packaged 0 skills\n")
        self.assertEqual(
            (self.root / "skills").read_text(encoding="utf-8"), "not a dir\n"
        )

    def test_all_continues_after_a_containment_failure_and_exits_one(self) -> None:
        outside_skill = self.make_outside_skill()
        os.symlink(outside_skill, self.root / "src" / "a-escape")
        good = self.root / "src" / "z-good"
        good.mkdir()
        (good / "SKILL.md").write_text("manifest\n", encoding="utf-8")

        result = self.run_package_cli("--all")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            result.stdout.splitlines(),
            [
                "Packaged my-skill -> skills/my-skill",
                "Packaged z-good -> skills/z-good",
            ],
        )
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertIn("a-escape", result.stderr)
        skills = self.root / "skills"
        self.assertEqual(
            sorted(entry.name for entry in skills.iterdir()),
            ["my-skill", "z-good"],
        )

    def test_all_continues_after_a_failure_and_exits_one(self) -> None:
        broken = self.root / "src" / "a-broken"
        broken.mkdir()
        real_manifest = broken / "real-manifest.md"
        real_manifest.write_text("manifest\n", encoding="utf-8")
        os.symlink(real_manifest, broken / "SKILL.md")
        good = self.root / "src" / "z-good"
        good.mkdir()
        (good / "SKILL.md").write_text("manifest\n", encoding="utf-8")

        result = self.run_package_cli("--all")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            result.stdout.splitlines(),
            [
                "Packaged my-skill -> skills/my-skill",
                "Packaged z-good -> skills/z-good",
            ],
        )
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertIn("a-broken", result.stderr)
        skills = self.root / "skills"
        self.assertEqual(
            sorted(entry.name for entry in skills.iterdir()),
            ["my-skill", "z-good"],
        )


class InProcessPackageSkillTest(PackageSkillCases):
    __test__ = True

    def run_package_cli(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return run_in_process_cli(*arguments, cwd=self.root)

    def test_replacement_failure_rolls_back_and_exits_one(self) -> None:
        self.assertEqual(self.run_package_cli("my-skill").returncode, 0)
        package = self.root / "skills" / "my-skill"
        (package / "old-marker.txt").write_text("old\n", encoding="utf-8")
        (self.source / "assets").mkdir()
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
            result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertTrue((package / "old-marker.txt").is_file())
        self.assertFalse(os.path.lexists(package / "assets"))
        self.assertEqual(
            sorted(entry.name for entry in (self.root / "skills").iterdir()),
            ["my-skill"],
        )

    def test_staging_allocation_failure_is_reported(self) -> None:
        with mock.patch(
            "package_skill.cli.tempfile.mkdtemp", side_effect=OSError("no temp")
        ):
            result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)

    def test_backup_allocation_failure_keeps_old_package(self) -> None:
        self.assertEqual(self.run_package_cli("my-skill").returncode, 0)
        package = self.root / "skills" / "my-skill"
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
            result = self.run_package_cli("my-skill")

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertEqual(sorted(entry.name for entry in package.iterdir()), old_entries)
        self.assertEqual(
            sorted(entry.name for entry in (self.root / "skills").iterdir()),
            ["my-skill"],
        )


class InstalledPackageSkillTest(PackageSkillCases):
    __test__ = True

    def run_package_cli(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return run_installed_cli(*arguments, cwd=self.root)


def load_tests(
    loader: unittest.TestLoader,
    tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(InProcessPackageSkillTest))
    suite.addTests(loader.loadTestsFromTestCase(InstalledPackageSkillTest))
    return suite


if __name__ == "__main__":
    unittest.main()
