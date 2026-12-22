"""Tests for shared runtime-skill staging."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from skill_staging import (
    StagingError,
    link_runtime_skill,
    stage_runtime_skill,
    stage_skill_with_spec,
)


class StagingTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.skill = self.temp / "my-skill"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("manifest\n", encoding="utf-8")

    def destination(self) -> Path:
        return self.temp / "staged" / "my-skill"


class RuntimeSkillStagingTest(StagingTestCase):
    def test_copies_manifest_and_runtime_resources_with_modes_and_exclusions(
        self,
    ) -> None:
        (self.skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (self.skill / "notes.txt").write_text("loose\n", encoding="utf-8")
        (self.skill / "tests").mkdir()
        (self.skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
        (self.skill / "unknown").mkdir()
        (self.skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
        for name in ("references", "scripts", "assets", "agents"):
            (self.skill / name).mkdir()
        manifest = self.skill / "SKILL.md"
        manifest.chmod(0o640)
        (self.skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        (self.skill / "references" / "guide.md").chmod(0o600)
        script = self.skill / "scripts" / "run.sh"
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        script.chmod(0o755)
        (self.skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
        (self.skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")

        destination = self.destination()
        stage_runtime_skill(self.skill, destination)

        self.assertEqual(
            sorted(
                path.relative_to(destination).as_posix()
                for path in destination.rglob("*")
                if path.is_file()
            ),
            [
                "SKILL.md",
                "agents/helper.md",
                "assets/logo.txt",
                "references/guide.md",
                "scripts/run.sh",
            ],
        )
        self.assertEqual(
            (destination / "SKILL.md").read_text(encoding="utf-8"),
            "manifest\n",
        )
        self.assertEqual(
            (destination / "scripts" / "run.sh").read_text(encoding="utf-8"),
            "#!/bin/sh\n",
        )
        self.assertEqual(
            stat.S_IMODE((destination / "SKILL.md").stat().st_mode),
            0o640,
        )
        self.assertEqual(
            stat.S_IMODE((destination / "references" / "guide.md").stat().st_mode),
            0o600,
        )
        self.assertEqual(
            stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode),
            0o755,
        )
        self.assertFalse((destination / "SPEC.md").exists())
        self.assertFalse((destination / "tests").exists())
        self.assertFalse((destination / "notes.txt").exists())
        self.assertFalse((destination / "unknown").exists())

    def test_copies_only_the_manifest_when_no_runtime_resources_exist(self) -> None:
        destination = self.destination()

        stage_runtime_skill(self.skill, destination)

        self.assertEqual(
            sorted(path.name for path in destination.iterdir()),
            ["SKILL.md"],
        )

    def test_copies_empty_runtime_resource_directories(self) -> None:
        (self.skill / "references").mkdir()
        (self.skill / "agents").mkdir()
        destination = self.destination()

        stage_runtime_skill(self.skill, destination)

        self.assertTrue((destination / "references").is_dir())
        self.assertTrue((destination / "agents").is_dir())
        self.assertFalse((destination / "scripts").exists())
        self.assertFalse((destination / "assets").exists())


class RuntimeSkillLinkingTest(StagingTestCase):
    def test_links_manifest_and_runtime_resources_with_relative_targets_and_exclusions(
        self,
    ) -> None:
        (self.skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (self.skill / "notes.txt").write_text("loose\n", encoding="utf-8")
        (self.skill / "tests").mkdir()
        (self.skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
        (self.skill / "unknown").mkdir()
        (self.skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
        for name in ("references", "scripts", "assets", "agents"):
            (self.skill / name).mkdir()
        (self.skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        (self.skill / "scripts" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (self.skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
        (self.skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
        destination = self.destination()

        link_runtime_skill(self.skill, destination)

        self.assertTrue(destination.is_dir())
        self.assertFalse(destination.is_symlink())
        entries = sorted(path.name for path in destination.iterdir())
        self.assertEqual(
            entries,
            [
                "SKILL.md",
                "agents",
                "assets",
                "references",
                "scripts",
            ],
        )
        for name in entries:
            link = destination / name
            with self.subTest(entry=name):
                self.assertTrue(link.is_symlink())
                target = os.readlink(link)
                self.assertFalse(os.path.isabs(target))
                self.assertEqual(link.resolve(), (self.skill / name).resolve())
        self.assertEqual(
            (destination / "SKILL.md").read_text(encoding="utf-8"),
            "manifest\n",
        )
        self.assertTrue(
            os.path.samefile(
                destination / "scripts" / "run.sh",
                self.skill / "scripts" / "run.sh",
            )
        )
        self.assertFalse((destination / "SPEC.md").exists())
        self.assertFalse((destination / "tests").exists())
        self.assertFalse((destination / "notes.txt").exists())
        self.assertFalse((destination / "unknown").exists())

    def test_links_only_the_manifest_when_no_runtime_resources_exist(self) -> None:
        destination = self.destination()

        link_runtime_skill(self.skill, destination)

        self.assertEqual(
            sorted(path.name for path in destination.iterdir()),
            ["SKILL.md"],
        )
        self.assertTrue((destination / "SKILL.md").is_symlink())

    def test_links_empty_runtime_resource_directories(self) -> None:
        (self.skill / "references").mkdir()
        (self.skill / "agents").mkdir()
        destination = self.destination()

        link_runtime_skill(self.skill, destination)

        self.assertTrue((destination / "references").is_symlink())
        self.assertTrue((destination / "agents").is_symlink())
        self.assertFalse((destination / "scripts").exists())
        self.assertFalse((destination / "assets").exists())


class WithSpecSkillStagingTest(StagingTestCase):
    def test_copies_runtime_skill_plus_spec_and_excludes_non_runtime_entries(
        self,
    ) -> None:
        (self.skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (self.skill / "SPEC.md").chmod(0o600)
        (self.skill / "notes.txt").write_text("loose\n", encoding="utf-8")
        (self.skill / "tests").mkdir()
        (self.skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
        (self.skill / "unknown").mkdir()
        (self.skill / "unknown" / "file.md").write_text("unknown\n", encoding="utf-8")
        (self.skill / "references").mkdir()
        (self.skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        script = self.skill / "scripts"
        script.mkdir()
        run = script / "run.sh"
        run.write_text("#!/bin/sh\n", encoding="utf-8")
        run.chmod(0o755)
        (self.skill / "assets").mkdir()
        (self.skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
        (self.skill / "agents").mkdir()
        (self.skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
        destination = self.destination()

        stage_skill_with_spec(self.skill, destination)

        self.assertEqual(
            sorted(
                path.relative_to(destination).as_posix()
                for path in destination.rglob("*")
                if path.is_file()
            ),
            [
                "SKILL.md",
                "SPEC.md",
                "agents/helper.md",
                "assets/logo.txt",
                "references/guide.md",
                "scripts/run.sh",
            ],
        )
        self.assertEqual(
            (destination / "SKILL.md").read_text(encoding="utf-8"),
            "manifest\n",
        )
        self.assertEqual(
            (destination / "SPEC.md").read_text(encoding="utf-8"),
            "spec\n",
        )
        self.assertEqual(
            stat.S_IMODE((destination / "SPEC.md").stat().st_mode),
            0o600,
        )
        self.assertEqual(
            stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode),
            0o755,
        )
        self.assertFalse((destination / "tests").exists())
        self.assertFalse((destination / "notes.txt").exists())
        self.assertFalse((destination / "unknown").exists())

    def test_omits_the_spec_when_absent(self) -> None:
        (self.skill / "references").mkdir()
        (self.skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        destination = self.destination()

        stage_skill_with_spec(self.skill, destination)

        self.assertEqual(
            sorted(
                path.relative_to(destination).as_posix()
                for path in destination.rglob("*")
                if path.is_file()
            ),
            ["SKILL.md", "references/guide.md"],
        )


class SkillStagingRejectionTest(StagingTestCase):
    def assert_rejected_by_all_operations(self, skill: Path, message: str) -> None:
        for operation, stage in (
            ("runtime", stage_runtime_skill),
            ("with-spec", stage_skill_with_spec),
            ("link", link_runtime_skill),
        ):
            with self.subTest(operation=operation):
                destination = (
                    Path(tempfile.mkdtemp(dir=self.temp, prefix=f"{operation}-"))
                    / "my-skill"
                )
                with self.assertRaises(StagingError) as raised:
                    stage(skill, destination)
                self.assertEqual(str(raised.exception), message)

    def test_missing_manifest_is_rejected_by_link_staging(self) -> None:
        manifest = self.skill / "SKILL.md"
        manifest.unlink()

        with self.assertRaises(StagingError) as raised:
            link_runtime_skill(self.skill, self.destination())

        self.assertEqual(
            str(raised.exception),
            f"skill manifest must be a regular file: {manifest}",
        )

    def test_symlinked_manifest_is_rejected(self) -> None:
        real = self.skill / "manifest.md"
        (self.skill / "SKILL.md").rename(real)
        manifest = self.skill / "SKILL.md"
        os.symlink(real, manifest)

        self.assert_rejected_by_all_operations(
            self.skill,
            f"skill manifest must not be a symlink: {manifest}",
        )

    def test_symlinked_spec_is_rejected_by_with_spec_staging(self) -> None:
        real = self.skill / "spec-real.md"
        real.write_text("spec\n", encoding="utf-8")
        spec = self.skill / "SPEC.md"
        os.symlink(real, spec)

        with self.assertRaises(StagingError) as raised:
            stage_skill_with_spec(self.skill, self.destination())

        self.assertEqual(
            str(raised.exception),
            f"skill spec must not be a symlink: {spec}",
        )

    def test_symlinked_runtime_resource_is_rejected(self) -> None:
        real = self.temp / "real-references"
        real.mkdir()
        (real / "guide.md").write_text("guide\n", encoding="utf-8")
        source = self.skill / "references"
        os.symlink(real, source)

        self.assert_rejected_by_all_operations(
            self.skill,
            f"skill runtime resource must not be a symlink: {source}",
        )

    def test_nested_runtime_symlinks_are_rejected(self) -> None:
        secret = self.temp / "secret.md"
        secret.write_text("secret\n", encoding="utf-8")
        outside = self.temp / "outside"
        outside.mkdir()
        (outside / "leak.md").write_text("leak\n", encoding="utf-8")
        references = self.skill / "references"
        references.mkdir()
        for kind, target in (("file", secret), ("directory", outside)):
            with self.subTest(kind=kind):
                link = references / f"leak-{kind}"
                os.symlink(target, link)
                self.assert_rejected_by_all_operations(
                    self.skill,
                    f"skill runtime resource must not contain a symlink: {link}",
                )
                link.unlink()

    def test_non_directory_runtime_resource_is_rejected(self) -> None:
        source = self.skill / "references"
        source.write_text("not a directory\n", encoding="utf-8")

        self.assert_rejected_by_all_operations(
            self.skill,
            f"skill runtime resource must be a directory: {source}",
        )


if __name__ == "__main__":
    unittest.main()
