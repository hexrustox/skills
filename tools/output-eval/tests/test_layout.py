"""Tests for the output-eval run layout."""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from output_eval.layout import (
    RESERVED_DESTINATIONS,
    RESERVED_DIRECTORY,
    Artifact,
    CaseLayout,
    RunLayout,
    StagingError,
    feedback_writable_artifact,
    grader_hidden_read_paths,
    harness_skill_location,
    is_reserved_harness_path,
    target_edit_protected_paths,
    workspace_harness_path,
)
from output_eval.suite import Fixture
from skill_repeats import PlannedRepeat, plan_repeats


class LayoutTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.run_root = self.temp / "run-abc"
        self.layout = RunLayout(self.run_root, "my-skill")

    def planned(
        self, case_id: str = "summarize-invoice", *, repeats: int = 1
    ) -> PlannedRepeat:
        return plan_repeats([case_id], repeats=repeats).entries[0]

    def case_directory(self, case_id: str = "summarize-invoice") -> Path:
        case = self.run_root / case_id
        case.mkdir(parents=True, exist_ok=True)
        return case


class RunLayoutLocationTest(LayoutTestCase):
    def test_case_view_exposes_the_case_and_workspace_locations(self) -> None:
        planned = self.planned()
        case = self.layout.case(planned)

        self.assertEqual(case.case_id, planned.case_id)
        self.assertEqual(case.directory, self.run_root / planned.directory_name)
        self.assertEqual(case.workspace, case.directory / "workspace")
        self.assertEqual(case.original_workspace, case.directory / "original")

    def test_layout_exposes_harness_and_role_working_directories(self) -> None:
        self.assertEqual(self.layout.run_root, self.run_root)
        self.assertEqual(self.layout.skill_id, "my-skill")
        self.assertEqual(self.layout.harness_directory, self.run_root / ".harness")
        self.assertEqual(
            self.layout.harness_skill_directory,
            self.run_root / ".harness" / "skill" / "my-skill",
        )
        self.assertEqual(
            harness_skill_location("my-skill"),
            ".harness/skill/my-skill",
        )
        planned = self.planned()
        self.assertEqual(
            self.layout.target_working_directory(planned),
            self.run_root / planned.directory_name / "workspace",
        )
        self.assertEqual(
            self.layout.grader_working_directory(planned),
            self.run_root / planned.directory_name,
        )
        self.assertEqual(
            self.layout.feedback_working_directory,
            self.run_root,
        )

    def test_case_views_follow_planned_repeat_directory_names(self) -> None:
        plan = plan_repeats(["summarize-invoice"], repeats=3)

        cases = tuple(self.layout.case(planned) for planned in plan.entries)

        self.assertEqual(
            [case.directory for case in cases],
            [
                self.run_root / "summarize-invoice",
                self.run_root / "summarize-invoice-2",
                self.run_root / "summarize-invoice-3",
            ],
        )
        self.assertEqual(
            [case.case_id for case in cases],
            ["summarize-invoice"] * 3,
        )
        self.assertEqual(
            [planned.repeat for planned in plan.entries],
            [1, 2, 3],
        )

    def test_case_view_uses_the_planned_directory_name(self) -> None:
        planned = PlannedRepeat(
            case_id="summarize-invoice",
            repeat=2,
            directory_name="planned-directory",
        )

        case = self.layout.case(planned)

        self.assertEqual(case.directory, self.run_root / "planned-directory")

    def test_role_working_directories_follow_the_planned_repeat(self) -> None:
        planned = plan_repeats(["summarize-invoice"], repeats=2).entries[1]

        self.assertEqual(
            self.layout.target_working_directory(planned),
            self.run_root / "summarize-invoice-2" / "workspace",
        )
        self.assertEqual(
            self.layout.grader_working_directory(planned),
            self.run_root / "summarize-invoice-2",
        )


class RunLayoutArtifactTest(LayoutTestCase):
    def test_all_nine_logical_artifacts_round_trip_at_their_disk_locations(
        self,
    ) -> None:
        case_id = "summarize-invoice"
        case_directory = self.case_directory(case_id)
        case = self.layout.case(self.planned(case_id))
        for artifact, disk_name in (
            (Artifact.PROMPT, "prompt.md"),
            (Artifact.ASSERTION, "assertion.json"),
            (Artifact.TARGET_TRANSCRIPT, "transcript.jsonl"),
            (Artifact.TARGET_STDERR, "stderr.txt"),
            (Artifact.OUTPUT, "output.md"),
            (Artifact.GRADE, "grade.json"),
            (Artifact.GRADER_TRANSCRIPT, "grader-transcript.jsonl"),
            (Artifact.GRADER_STDERR, "grader-stderr.txt"),
        ):
            with self.subTest(artifact=artifact):
                content = f"content for {artifact.name}\n"
                case.write(artifact, content)
                self.assertEqual(case.read(artifact), content)
                self.assertEqual(
                    (case_directory / disk_name).read_text(encoding="utf-8"),
                    content,
                )

        feedback = "feedback\n"
        self.layout.write(Artifact.FEEDBACK, feedback)
        self.assertEqual(self.layout.read(Artifact.FEEDBACK), feedback)
        self.assertEqual(
            (self.run_root / "feedback.md").read_text(encoding="utf-8"),
            feedback,
        )

    def test_missing_artifacts_raise_file_not_found_unchanged(self) -> None:
        case = self.layout.case(self.planned())
        with self.assertRaises(FileNotFoundError):
            case.read(Artifact.PROMPT)
        with self.assertRaises(FileNotFoundError):
            self.layout.read(Artifact.FEEDBACK)

    def test_invalid_utf8_raises_unicode_decode_error_unchanged(self) -> None:
        case_directory = self.case_directory()
        (case_directory / "output.md").write_bytes(b"\xff\xfe")
        (self.run_root / "feedback.md").write_bytes(b"\xff\xfe")

        with self.assertRaises(UnicodeDecodeError):
            self.layout.case(self.planned()).read(Artifact.OUTPUT)
        with self.assertRaises(UnicodeDecodeError):
            self.layout.read(Artifact.FEEDBACK)

    def test_ordinary_os_errors_cross_the_seam_unchanged(self) -> None:
        case_directory = self.case_directory()
        (case_directory / "grade.json").mkdir()
        (self.run_root / "feedback.md").mkdir()

        with self.assertRaises(IsADirectoryError):
            self.layout.case(self.planned()).read(Artifact.GRADE)
        with self.assertRaises(IsADirectoryError):
            self.layout.read(Artifact.FEEDBACK)
        with self.assertRaises(IsADirectoryError):
            self.layout.case(self.planned()).write(Artifact.GRADE, "{}")
        with self.assertRaises(IsADirectoryError):
            self.layout.write(Artifact.FEEDBACK, "feedback\n")

    def test_run_and_case_artifacts_are_not_interchangeable(self) -> None:
        case = self.layout.case(self.planned())

        for name, operation in (
            ("run read of a case artifact", lambda: self.layout.read(Artifact.PROMPT)),
            (
                "run write of a case artifact",
                lambda: self.layout.write(Artifact.OUTPUT, "output\n"),
            ),
            (
                "case read of the feedback artifact",
                lambda: case.read(Artifact.FEEDBACK),
            ),
            (
                "case write of the feedback artifact",
                lambda: case.write(Artifact.FEEDBACK, "feedback\n"),
            ),
        ):
            with (
                self.subTest(operation=name),
                self.assertRaises(ValueError),
            ):
                operation()


class WorkspaceDigestTest(LayoutTestCase):
    def test_content_changes_change_the_digest(self) -> None:
        case = self.layout.case(self.planned())
        case.workspace.mkdir(parents=True)
        path = case.workspace / "nested" / "result.txt"
        path.parent.mkdir()
        path.write_text("first\n", encoding="utf-8")

        before = case.workspace_digests()
        unchanged = case.workspace_digests()
        path.write_text("second\n", encoding="utf-8")
        after = case.workspace_digests()

        expected = hashlib.sha256(b"first\n").hexdigest()
        self.assertEqual(before, {"nested/result.txt": expected})
        self.assertEqual(unchanged, before)
        self.assertNotEqual(after, before)
        self.assertEqual(
            after,
            {
                "nested/result.txt": hashlib.sha256(b"second\n").hexdigest(),
            },
        )

    def test_symlinks_and_non_regular_entries_are_ignored(self) -> None:
        case = self.layout.case(self.planned())
        case.workspace.mkdir(parents=True)
        regular = case.workspace / "regular.txt"
        regular.write_text("regular\n", encoding="utf-8")
        outside = self.temp / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        os.symlink(outside, case.workspace / "linked.txt")
        outside_dir = self.temp / "outside-dir"
        outside_dir.mkdir()
        (outside_dir / "nested.txt").write_text("nested\n", encoding="utf-8")
        os.symlink(outside_dir, case.workspace / "linked-dir")
        if hasattr(os, "mkfifo"):
            os.mkfifo(case.workspace / "pipe")

        digests = case.workspace_digests()

        self.assertEqual(set(digests), {"regular.txt"})

    def test_digests_cover_only_the_workspace_not_the_original_workspace(self) -> None:
        case = self.layout.case(self.planned())
        case.workspace.mkdir(parents=True)
        case.original_workspace.mkdir()
        (case.workspace / "edited.txt").write_text("edited\n", encoding="utf-8")
        (case.original_workspace / "fixture.txt").write_text(
            "fixture\n", encoding="utf-8"
        )

        digests = case.workspace_digests()

        self.assertEqual(
            digests,
            {"edited.txt": hashlib.sha256(b"edited\n").hexdigest()},
        )


class WorkspaceStagingTest(LayoutTestCase):
    def fixtures_directory(self, case_id: str = "summarize-invoice") -> Path:
        directory = self.temp / "source-case" / case_id / "files"
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def test_create_makes_the_case_directory_and_an_empty_workspace(self) -> None:
        self.run_root.mkdir()
        case = self.layout.case(self.planned())

        case.create_case_directory()

        self.assertTrue(case.directory.is_dir())
        self.assertFalse(case.workspace.exists())

        case.create_workspace()

        self.assertTrue(case.workspace.is_dir())
        self.assertEqual(list(case.directory.iterdir()), [case.workspace])

    def test_stage_fixtures_creates_an_empty_original_workspace_without_fixtures(
        self,
    ) -> None:
        self.run_root.mkdir()
        case = self.layout.case(self.planned())
        case.create_case_directory()
        case.create_workspace()

        case.stage_fixtures(self.fixtures_directory(), ())

        self.assertTrue(case.original_workspace.is_dir())
        self.assertEqual(list(case.original_workspace.iterdir()), [])
        self.assertEqual(list(case.workspace.iterdir()), [])

    def test_stage_fixtures_copies_mapped_files_to_workspace_and_original(
        self,
    ) -> None:
        fixtures = self.fixtures_directory()
        invoice = fixtures / "input" / "invoice.txt"
        invoice.parent.mkdir()
        invoice.write_text("Total: 42\n", encoding="utf-8")
        invoice.chmod(0o640)
        notes = fixtures / "notes.md"
        notes.write_text("Notes\n", encoding="utf-8")
        notes.chmod(0o600)
        (fixtures / "unused.txt").write_text("unused\n", encoding="utf-8")
        self.run_root.mkdir()
        case = self.layout.case(self.planned())
        case.create_case_directory()
        case.create_workspace()

        case.stage_fixtures(
            fixtures,
            (
                Fixture(source="input/invoice.txt", destination="input/invoice.txt"),
                Fixture(source="notes.md", destination="docs/notes.md"),
            ),
        )

        for destination in (case.workspace, case.original_workspace):
            with self.subTest(destination=destination.name):
                self.assertEqual(
                    sorted(
                        path.relative_to(destination).as_posix()
                        for path in destination.rglob("*")
                        if path.is_file()
                    ),
                    ["docs/notes.md", "input/invoice.txt"],
                )
                self.assertEqual(
                    (destination / "input" / "invoice.txt").read_text(encoding="utf-8"),
                    "Total: 42\n",
                )
                self.assertEqual(
                    (destination / "docs" / "notes.md").read_text(encoding="utf-8"),
                    "Notes\n",
                )
                self.assertEqual(
                    stat.S_IMODE(
                        (destination / "input" / "invoice.txt").stat().st_mode
                    ),
                    0o640,
                )
                self.assertEqual(
                    stat.S_IMODE((destination / "docs" / "notes.md").stat().st_mode),
                    0o600,
                )
        self.assertEqual(
            stat.S_IMODE(invoice.stat().st_mode),
            0o640,
        )
        self.assertEqual(
            stat.S_IMODE(notes.stat().st_mode),
            0o600,
        )


class SkillStagingTest(LayoutTestCase):
    def make_skill(self) -> Path:
        skill = self.temp / "my-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_text("manifest\n", encoding="utf-8")
        return skill

    def workspace_stager(self, skill: Path):
        self.run_root.mkdir()
        case = self.layout.case(self.planned())
        case.create_case_directory()
        case.create_workspace()
        return case, lambda: case.stage_skill_resources(skill)

    def assert_rejected_by_both_destinations(
        self, skill: Path, message: str
    ) -> CaseLayout:
        case, stage_workspace = self.workspace_stager(skill)
        for destination, stage in (
            ("workspace", stage_workspace),
            (
                "harness",
                lambda: self.layout.stage_harness_skill_resources(skill),
            ),
        ):
            with self.subTest(destination=destination):
                with self.assertRaises(StagingError) as raised:
                    stage()
                self.assertEqual(str(raised.exception), message)
        return case

    def test_workspace_skill_staging_copies_manifest_and_runtime_resources_without_spec(
        self,
    ) -> None:
        skill = self.make_skill()
        (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (skill / "notes.txt").write_text("loose\n", encoding="utf-8")
        (skill / "tests").mkdir()
        (skill / "tests" / "secret.md").write_text("case data\n", encoding="utf-8")
        for name in ("references", "scripts", "assets", "agents"):
            (skill / name).mkdir()
        (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        script = skill / "scripts" / "run.sh"
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        script.chmod(0o755)
        (skill / "assets" / "logo.txt").write_text("logo\n", encoding="utf-8")
        (skill / "agents" / "helper.md").write_text("helper\n", encoding="utf-8")
        self.run_root.mkdir()
        case = self.layout.case(self.planned())
        case.create_case_directory()
        case.create_workspace()

        case.stage_skill_resources(skill)

        destination = case.workspace / ".opencode" / "skills" / "my-skill"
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
            stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode),
            0o755,
        )

    def test_harness_skill_staging_includes_spec_when_present(self) -> None:
        skill = self.make_skill()
        (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
        (skill / "references").mkdir()
        (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
        (skill / "notes.txt").write_text("loose\n", encoding="utf-8")

        self.layout.stage_harness_skill_resources(skill)

        destination = self.layout.harness_skill_directory
        self.assertEqual(
            sorted(
                path.relative_to(destination).as_posix()
                for path in destination.rglob("*")
                if path.is_file()
            ),
            ["SKILL.md", "SPEC.md", "references/guide.md"],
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
            (destination / "references" / "guide.md").read_text(encoding="utf-8"),
            "guide\n",
        )

    def test_harness_skill_staging_omits_a_missing_spec(self) -> None:
        skill = self.make_skill()

        self.layout.stage_harness_skill_resources(skill)

        destination = self.layout.harness_skill_directory
        self.assertEqual(
            sorted(
                path.relative_to(destination).as_posix()
                for path in destination.rglob("*")
                if path.is_file()
            ),
            ["SKILL.md"],
        )

    def test_symlinked_manifest_is_rejected(self) -> None:
        skill = self.make_skill()
        real = skill / "manifest.md"
        (skill / "SKILL.md").rename(real)
        manifest = skill / "SKILL.md"
        os.symlink(real, manifest)

        self.assert_rejected_by_both_destinations(
            skill,
            f"skill manifest must not be a symlink: {manifest}",
        )

    def test_symlinked_spec_is_rejected(self) -> None:
        skill = self.make_skill()
        real = skill / "spec-real.md"
        real.write_text("spec\n", encoding="utf-8")
        spec = skill / "SPEC.md"
        os.symlink(real, spec)

        with self.assertRaises(StagingError) as raised:
            self.layout.stage_harness_skill_resources(skill)

        self.assertEqual(
            str(raised.exception),
            f"skill spec must not be a symlink: {spec}",
        )

    def test_symlinked_runtime_resource_is_rejected(self) -> None:
        skill = self.make_skill()
        real = self.temp / "real-references"
        real.mkdir()
        (real / "guide.md").write_text("guide\n", encoding="utf-8")
        source = skill / "references"
        os.symlink(real, source)

        self.assert_rejected_by_both_destinations(
            skill,
            f"skill runtime resource must not be a symlink: {source}",
        )

    def test_symlinked_nested_runtime_resource_content_is_rejected(self) -> None:
        skill = self.make_skill()
        (skill / "tests").mkdir()
        secret = skill / "tests" / "secret.md"
        secret.write_text("secret\n", encoding="utf-8")
        references = skill / "references"
        references.mkdir()
        link = references / "leak.md"
        os.symlink(secret, link)

        case = self.assert_rejected_by_both_destinations(
            skill,
            f"skill runtime resource must not contain a symlink: {link}",
        )
        self.assertFalse(
            (
                case.workspace / ".opencode" / "skills" / "my-skill" / "references"
            ).exists()
        )

    def test_non_directory_runtime_resource_is_rejected(self) -> None:
        skill = self.make_skill()
        source = skill / "references"
        source.write_text("not a directory\n", encoding="utf-8")

        self.assert_rejected_by_both_destinations(
            skill,
            f"skill runtime resource must be a directory: {source}",
        )


class ReservedHarnessNameTest(unittest.TestCase):
    def test_reserved_harness_names_cover_files_and_the_reserved_directory(
        self,
    ) -> None:
        self.assertEqual(
            RESERVED_DESTINATIONS,
            frozenset({"opencode.json", "opencode.jsonc", "AGENTS.md", "CLAUDE.md"}),
        )
        self.assertEqual(RESERVED_DIRECTORY, ".opencode")
        for destination in (
            "opencode.json",
            "opencode.jsonc",
            "AGENTS.md",
            "CLAUDE.md",
            ".opencode",
            ".opencode/skills/my-skill/SKILL.md",
        ):
            with self.subTest(destination=destination):
                self.assertTrue(is_reserved_harness_path(destination))
        for destination in (
            "docs/AGENTS.md",
            "docs/opencode.json",
            "workspace/.opencode",
            "notes.txt",
        ):
            with self.subTest(destination=destination):
                self.assertFalse(is_reserved_harness_path(destination))
        self.assertEqual(workspace_harness_path(), "workspace/.opencode")


class RoleVisibilityFactTest(unittest.TestCase):
    def test_target_edit_protects_reserved_harness_paths(self) -> None:
        self.assertEqual(
            target_edit_protected_paths(),
            (
                ".opencode",
                "AGENTS.md",
                "CLAUDE.md",
                "opencode.json",
                "opencode.jsonc",
            ),
        )

    def test_grader_read_hides_target_transcript_stderr_and_harness_state(
        self,
    ) -> None:
        self.assertEqual(
            grader_hidden_read_paths(),
            (
                "transcript.jsonl",
                "stderr.txt",
                ".opencode",
                "workspace/.opencode",
            ),
        )

    def test_feedback_may_write_the_advisory_artifact(self) -> None:
        self.assertEqual(feedback_writable_artifact(), "feedback.md")


class LayoutAdapterIndependenceTest(unittest.TestCase):
    def test_importing_the_layout_does_not_import_the_opencode_adapter(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; import output_eval.layout; "
                    "raise SystemExit('opencode_adapter' in sys.modules)"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
