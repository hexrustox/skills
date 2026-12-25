"""Tests for the output-eval run layout."""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys

import pytest
from output_eval.layout import (
    RESERVED_DESTINATIONS,
    RESERVED_DIRECTORY,
    Artifact,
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


def test_case_view_exposes_the_case_and_workspace_locations(
    run_layout, layout_run_root, planned_repeat
) -> None:
    planned = planned_repeat()
    case = run_layout.case(planned)

    assert case.case_id == planned.case_id
    assert case.directory == layout_run_root / planned.directory_name
    assert case.workspace == case.directory / "workspace"
    assert case.original_workspace == case.directory / "original"


def test_layout_exposes_harness_and_role_working_directories(
    run_layout, layout_run_root, planned_repeat
) -> None:
    assert run_layout.run_root == layout_run_root
    assert run_layout.skill_id == "my-skill"
    assert run_layout.harness_directory == layout_run_root / ".harness"
    assert (
        run_layout.harness_skill_directory
        == layout_run_root / ".harness" / "skill" / "my-skill"
    )
    assert harness_skill_location("my-skill") == ".harness/skill/my-skill"
    planned = planned_repeat()
    assert (
        run_layout.target_working_directory(planned)
        == layout_run_root / planned.directory_name / "workspace"
    )
    assert (
        run_layout.grader_working_directory(planned)
        == layout_run_root / planned.directory_name
    )
    assert run_layout.feedback_working_directory == layout_run_root


def test_case_views_follow_planned_repeat_directory_names(
    run_layout, layout_run_root
) -> None:
    plan = plan_repeats(["summarize-invoice"], repeats=3)

    cases = tuple(run_layout.case(planned) for planned in plan.entries)

    assert [case.directory for case in cases] == [
        layout_run_root / "summarize-invoice",
        layout_run_root / "summarize-invoice-2",
        layout_run_root / "summarize-invoice-3",
    ]
    assert [case.case_id for case in cases] == ["summarize-invoice"] * 3
    assert [planned.repeat for planned in plan.entries] == [1, 2, 3]


def test_case_view_uses_the_planned_directory_name(run_layout, layout_run_root) -> None:
    planned = PlannedRepeat(
        case_id="summarize-invoice",
        repeat=2,
        directory_name="planned-directory",
    )

    case = run_layout.case(planned)

    assert case.directory == layout_run_root / "planned-directory"


def test_role_working_directories_follow_the_planned_repeat(
    run_layout, layout_run_root
) -> None:
    planned = plan_repeats(["summarize-invoice"], repeats=2).entries[1]

    assert (
        run_layout.target_working_directory(planned)
        == layout_run_root / "summarize-invoice-2" / "workspace"
    )
    assert (
        run_layout.grader_working_directory(planned)
        == layout_run_root / "summarize-invoice-2"
    )


@pytest.mark.parametrize(
    ("artifact", "disk_name"),
    [
        pytest.param(Artifact.PROMPT, "prompt.md", id="artifact=prompt.md"),
        pytest.param(
            Artifact.ASSERTION, "assertion.json", id="artifact=assertion.json"
        ),
        pytest.param(
            Artifact.TARGET_TRANSCRIPT,
            "transcript.jsonl",
            id="artifact=transcript.jsonl",
        ),
        pytest.param(Artifact.TARGET_STDERR, "stderr.txt", id="artifact=stderr.txt"),
        pytest.param(Artifact.OUTPUT, "output.md", id="artifact=output.md"),
        pytest.param(Artifact.GRADE, "grade.json", id="artifact=grade.json"),
        pytest.param(
            Artifact.GRADER_TRANSCRIPT,
            "grader-transcript.jsonl",
            id="artifact=grader-transcript.jsonl",
        ),
        pytest.param(
            Artifact.GRADER_STDERR,
            "grader-stderr.txt",
            id="artifact=grader-stderr.txt",
        ),
        pytest.param(Artifact.FEEDBACK, "feedback.md", id="artifact=feedback.md"),
    ],
)
def test_all_nine_logical_artifacts_round_trip_at_their_disk_locations(
    artifact,
    disk_name,
    run_layout,
    layout_run_root,
    planned_repeat,
    layout_case_directory,
) -> None:
    case_id = "summarize-invoice"
    case_directory = layout_case_directory(case_id)
    case = run_layout.case(planned_repeat(case_id))
    if artifact is Artifact.FEEDBACK:
        feedback = "feedback\n"
        run_layout.write(Artifact.FEEDBACK, feedback)
        assert run_layout.read(Artifact.FEEDBACK) == feedback
        assert (layout_run_root / disk_name).read_text(encoding="utf-8") == feedback
        return

    content = f"content for {artifact.name}\n"
    case.write(artifact, content)
    assert case.read(artifact) == content
    assert (case_directory / disk_name).read_text(encoding="utf-8") == content


def test_missing_artifacts_raise_file_not_found_unchanged(
    run_layout, planned_repeat
) -> None:
    case = run_layout.case(planned_repeat())
    with pytest.raises(FileNotFoundError):
        case.read(Artifact.PROMPT)
    with pytest.raises(FileNotFoundError):
        run_layout.read(Artifact.FEEDBACK)


def test_invalid_utf8_raises_unicode_decode_error_unchanged(
    run_layout, layout_run_root, planned_repeat, layout_case_directory
) -> None:
    case_directory = layout_case_directory()
    (case_directory / "output.md").write_bytes(b"\xff\xfe")
    (layout_run_root / "feedback.md").write_bytes(b"\xff\xfe")

    with pytest.raises(UnicodeDecodeError):
        run_layout.case(planned_repeat()).read(Artifact.OUTPUT)
    with pytest.raises(UnicodeDecodeError):
        run_layout.read(Artifact.FEEDBACK)


def test_ordinary_os_errors_cross_the_seam_unchanged(
    run_layout, layout_run_root, planned_repeat, layout_case_directory
) -> None:
    case_directory = layout_case_directory()
    (case_directory / "grade.json").mkdir()
    (layout_run_root / "feedback.md").mkdir()

    with pytest.raises(IsADirectoryError):
        run_layout.case(planned_repeat()).read(Artifact.GRADE)
    with pytest.raises(IsADirectoryError):
        run_layout.read(Artifact.FEEDBACK)
    with pytest.raises(IsADirectoryError):
        run_layout.case(planned_repeat()).write(Artifact.GRADE, "{}")
    with pytest.raises(IsADirectoryError):
        run_layout.write(Artifact.FEEDBACK, "feedback\n")


@pytest.mark.parametrize(
    ("owner", "operation", "artifact", "content"),
    [
        pytest.param(
            "run",
            "read",
            Artifact.PROMPT,
            "",
            id="operation=run read of a case artifact",
        ),
        pytest.param(
            "run",
            "write",
            Artifact.OUTPUT,
            "output\n",
            id="operation=run write of a case artifact",
        ),
        pytest.param(
            "case",
            "read",
            Artifact.FEEDBACK,
            "",
            id="operation=case read of the feedback artifact",
        ),
        pytest.param(
            "case",
            "write",
            Artifact.FEEDBACK,
            "feedback\n",
            id="operation=case write of the feedback artifact",
        ),
    ],
)
def test_run_and_case_artifacts_are_not_interchangeable(
    owner, operation, artifact, content, run_layout, planned_repeat
) -> None:
    case = run_layout.case(planned_repeat())
    target = run_layout if owner == "run" else case
    with pytest.raises(ValueError):
        if operation == "read":
            target.read(artifact)
        else:
            target.write(artifact, content)


def test_content_changes_change_the_digest(run_layout, planned_repeat) -> None:
    case = run_layout.case(planned_repeat())
    case.workspace.mkdir(parents=True)
    path = case.workspace / "nested" / "result.txt"
    path.parent.mkdir()
    path.write_text("first\n", encoding="utf-8")

    before = case.workspace_digests()
    unchanged = case.workspace_digests()
    path.write_text("second\n", encoding="utf-8")
    after = case.workspace_digests()

    expected = hashlib.sha256(b"first\n").hexdigest()
    assert before == {"nested/result.txt": expected}
    assert unchanged == before
    assert after != before
    assert after == {
        "nested/result.txt": hashlib.sha256(b"second\n").hexdigest(),
    }


def test_symlinks_and_non_regular_entries_are_ignored(
    run_layout, temp_dir, planned_repeat
) -> None:
    case = run_layout.case(planned_repeat())
    case.workspace.mkdir(parents=True)
    regular = case.workspace / "regular.txt"
    regular.write_text("regular\n", encoding="utf-8")
    outside = temp_dir / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    os.symlink(outside, case.workspace / "linked.txt")
    outside_dir = temp_dir / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "nested.txt").write_text("nested\n", encoding="utf-8")
    os.symlink(outside_dir, case.workspace / "linked-dir")
    if hasattr(os, "mkfifo"):
        os.mkfifo(case.workspace / "pipe")

    digests = case.workspace_digests()

    assert set(digests) == {"regular.txt"}


def test_digests_cover_only_the_workspace_not_the_original_workspace(
    run_layout, planned_repeat
) -> None:
    case = run_layout.case(planned_repeat())
    case.workspace.mkdir(parents=True)
    case.original_workspace.mkdir()
    (case.workspace / "edited.txt").write_text("edited\n", encoding="utf-8")
    (case.original_workspace / "fixture.txt").write_text("fixture\n", encoding="utf-8")

    digests = case.workspace_digests()

    assert digests == {"edited.txt": hashlib.sha256(b"edited\n").hexdigest()}


def test_create_makes_the_case_directory_and_an_empty_workspace(
    run_layout, layout_run_root, planned_repeat
) -> None:
    layout_run_root.mkdir()
    case = run_layout.case(planned_repeat())

    case.create_case_directory()

    assert case.directory.is_dir()
    assert not case.workspace.exists()

    case.create_workspace()

    assert case.workspace.is_dir()
    assert list(case.directory.iterdir()) == [case.workspace]


def test_stage_fixtures_creates_an_empty_original_workspace_without_fixtures(
    layout_workspace_case, layout_fixtures_directory
) -> None:
    case = layout_workspace_case

    case.stage_fixtures(layout_fixtures_directory(), ())

    assert case.original_workspace.is_dir()
    assert list(case.original_workspace.iterdir()) == []
    assert list(case.workspace.iterdir()) == []


def test_stage_fixtures_copies_mapped_files_to_workspace_and_original(
    layout_workspace_case, layout_fixtures_directory
) -> None:
    fixtures = layout_fixtures_directory()
    invoice = fixtures / "input" / "invoice.txt"
    invoice.parent.mkdir()
    invoice.write_text("Total: 42\n", encoding="utf-8")
    invoice.chmod(0o640)
    notes = fixtures / "notes.md"
    notes.write_text("Notes\n", encoding="utf-8")
    notes.chmod(0o600)
    (fixtures / "unused.txt").write_text("unused\n", encoding="utf-8")
    case = layout_workspace_case

    case.stage_fixtures(
        fixtures,
        (
            Fixture(source="input/invoice.txt", destination="input/invoice.txt"),
            Fixture(source="notes.md", destination="docs/notes.md"),
        ),
    )

    for destination in (case.workspace, case.original_workspace):
        assert sorted(
            path.relative_to(destination).as_posix()
            for path in destination.rglob("*")
            if path.is_file()
        ) == ["docs/notes.md", "input/invoice.txt"]
        assert (destination / "input" / "invoice.txt").read_text(
            encoding="utf-8"
        ) == "Total: 42\n"
        assert (destination / "docs" / "notes.md").read_text(
            encoding="utf-8"
        ) == "Notes\n"
        assert (
            stat.S_IMODE((destination / "input" / "invoice.txt").stat().st_mode)
            == 0o640
        )
        assert stat.S_IMODE((destination / "docs" / "notes.md").stat().st_mode) == 0o600
    assert stat.S_IMODE(invoice.stat().st_mode) == 0o640
    assert stat.S_IMODE(notes.stat().st_mode) == 0o600


def test_workspace_skill_staging_copies_manifest_and_runtime_resources_without_spec(
    layout_workspace_case, layout_skill
) -> None:
    skill = layout_skill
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
    case = layout_workspace_case

    case.stage_skill_resources(skill)

    destination = case.workspace / ".opencode" / "skills" / "my-skill"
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
    assert stat.S_IMODE((destination / "scripts" / "run.sh").stat().st_mode) == 0o755


def test_harness_skill_staging_includes_spec_when_present(
    run_layout, layout_skill
) -> None:
    skill = layout_skill
    (skill / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (skill / "references").mkdir()
    (skill / "references" / "guide.md").write_text("guide\n", encoding="utf-8")
    (skill / "notes.txt").write_text("loose\n", encoding="utf-8")

    run_layout.stage_harness_skill_resources(skill)

    destination = run_layout.harness_skill_directory
    assert sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    ) == ["SKILL.md", "SPEC.md", "references/guide.md"]
    assert (destination / "SKILL.md").read_text(encoding="utf-8") == "manifest\n"
    assert (destination / "SPEC.md").read_text(encoding="utf-8") == "spec\n"
    assert (destination / "references" / "guide.md").read_text(
        encoding="utf-8"
    ) == "guide\n"


def test_harness_skill_staging_omits_a_missing_spec(run_layout, layout_skill) -> None:
    skill = layout_skill

    run_layout.stage_harness_skill_resources(skill)

    destination = run_layout.harness_skill_directory
    assert sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file()
    ) == ["SKILL.md"]


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("workspace", id="destination=workspace"),
        pytest.param("harness", id="destination=harness"),
    ],
)
def test_symlinked_manifest_is_rejected(
    destination, layout_skill, assert_skill_staging_rejected
) -> None:
    skill = layout_skill
    real = skill / "manifest.md"
    (skill / "SKILL.md").rename(real)
    manifest = skill / "SKILL.md"
    os.symlink(real, manifest)

    assert_skill_staging_rejected(
        skill,
        destination,
        f"skill manifest must not be a symlink: {manifest}",
    )


def test_symlinked_spec_is_rejected(layout_skill, run_layout) -> None:
    skill = layout_skill
    real = skill / "spec-real.md"
    real.write_text("spec\n", encoding="utf-8")
    spec = skill / "SPEC.md"
    os.symlink(real, spec)

    with pytest.raises(StagingError) as raised:
        run_layout.stage_harness_skill_resources(skill)

    assert str(raised.value) == f"skill spec must not be a symlink: {spec}"


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("workspace", id="destination=workspace"),
        pytest.param("harness", id="destination=harness"),
    ],
)
def test_symlinked_runtime_resource_is_rejected(
    destination, layout_skill, temp_dir, assert_skill_staging_rejected
) -> None:
    skill = layout_skill
    real = temp_dir / "real-references"
    real.mkdir()
    (real / "guide.md").write_text("guide\n", encoding="utf-8")
    source = skill / "references"
    os.symlink(real, source)

    assert_skill_staging_rejected(
        skill,
        destination,
        f"skill runtime resource must not be a symlink: {source}",
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("workspace", id="destination=workspace"),
        pytest.param("harness", id="destination=harness"),
    ],
)
def test_symlinked_nested_runtime_resource_content_is_rejected(
    destination, layout_skill, layout_workspace_case, assert_skill_staging_rejected
) -> None:
    skill = layout_skill
    (skill / "tests").mkdir()
    secret = skill / "tests" / "secret.md"
    secret.write_text("secret\n", encoding="utf-8")
    references = skill / "references"
    references.mkdir()
    link = references / "leak.md"
    os.symlink(secret, link)

    assert_skill_staging_rejected(
        skill,
        destination,
        f"skill runtime resource must not contain a symlink: {link}",
    )
    assert not (
        layout_workspace_case.workspace
        / ".opencode"
        / "skills"
        / "my-skill"
        / "references"
    ).exists()


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("workspace", id="destination=workspace"),
        pytest.param("harness", id="destination=harness"),
    ],
)
def test_non_directory_runtime_resource_is_rejected(
    destination, layout_skill, assert_skill_staging_rejected
) -> None:
    skill = layout_skill
    source = skill / "references"
    source.write_text("not a directory\n", encoding="utf-8")

    assert_skill_staging_rejected(
        skill,
        destination,
        f"skill runtime resource must be a directory: {source}",
    )


@pytest.mark.parametrize(
    ("destination", "reserved"),
    [
        pytest.param("opencode.json", True, id="destination=opencode.json"),
        pytest.param("opencode.jsonc", True, id="destination=opencode.jsonc"),
        pytest.param("AGENTS.md", True, id="destination=AGENTS.md"),
        pytest.param("CLAUDE.md", True, id="destination=CLAUDE.md"),
        pytest.param(".opencode", True, id="destination=.opencode"),
        pytest.param(
            ".opencode/skills/my-skill/SKILL.md",
            True,
            id="destination=.opencode/skills/my-skill/SKILL.md",
        ),
        pytest.param("docs/AGENTS.md", False, id="destination=docs/AGENTS.md"),
        pytest.param("docs/opencode.json", False, id="destination=docs/opencode.json"),
        pytest.param(
            "workspace/.opencode", False, id="destination=workspace/.opencode"
        ),
        pytest.param("notes.txt", False, id="destination=notes.txt"),
    ],
)
def test_reserved_harness_names_cover_files_and_the_reserved_directory(
    destination, reserved
) -> None:
    assert RESERVED_DESTINATIONS == frozenset(
        {"opencode.json", "opencode.jsonc", "AGENTS.md", "CLAUDE.md"}
    )
    assert RESERVED_DIRECTORY == ".opencode"
    assert is_reserved_harness_path(destination) is reserved
    assert workspace_harness_path() == "workspace/.opencode"


def test_target_edit_protects_reserved_harness_paths() -> None:
    assert target_edit_protected_paths() == (
        ".opencode",
        "AGENTS.md",
        "CLAUDE.md",
        "opencode.json",
        "opencode.jsonc",
    )


def test_grader_read_hides_target_transcript_stderr_and_harness_state() -> None:
    assert grader_hidden_read_paths() == (
        "transcript.jsonl",
        "stderr.txt",
        ".opencode",
        "workspace/.opencode",
    )


def test_feedback_may_write_the_advisory_artifact() -> None:
    assert feedback_writable_artifact() == "feedback.md"


def test_importing_the_layout_does_not_import_the_opencode_adapter() -> None:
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

    assert result.returncode == 0, result.stderr
