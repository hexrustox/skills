"""Tests for target role permission declarations through the OpenCode adapter."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import opencode_adapter
import pytest
from output_eval.errors import EvaluationError
from output_eval.suite import load_suite
from output_eval.target import prepare_case, target_profile


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        pytest.param("input.txt", True, id="path=input.txt"),
        pytest.param("nested/input.txt", True, id="path=nested/input.txt"),
        pytest.param(
            ".opencode/opencode.json", True, id="path=.opencode/opencode.json"
        ),
        pytest.param(
            ".opencode/skills/my-skill/SKILL.md",
            True,
            id="path=.opencode/skills/my-skill/SKILL.md",
        ),
        pytest.param("AGENTS.md", True, id="path=AGENTS.md"),
        pytest.param(
            "/run/case/workspace/input.txt",
            True,
            id="path=/run/case/workspace/input.txt",
        ),
        pytest.param("../outside.txt", False, id="path=../outside.txt"),
        pytest.param("../other/input.txt", False, id="path=../other/input.txt"),
        pytest.param("../original", False, id="path=../original"),
        pytest.param("../original/input.txt", False, id="path=../original/input.txt"),
        pytest.param("/etc/passwd", False, id="path=/etc/passwd"),
        pytest.param("/run/case/outside.txt", False, id="path=/run/case/outside.txt"),
        pytest.param("/run/case/original", False, id="path=/run/case/original"),
        pytest.param(
            "/run/case/original/input.txt",
            False,
            id="path=/run/case/original/input.txt",
        ),
    ],
)
def test_reads_the_workspace_but_not_outside_paths(path, allowed) -> None:
    profile = target_profile(Path("/run/case/workspace"), "my-skill")

    assert profile.allows("read", path) is allowed


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        pytest.param("input.txt", True, id="path=input.txt"),
        pytest.param("nested/result.md", True, id="path=nested/result.md"),
        pytest.param(
            "/run/case/workspace/result.md",
            True,
            id="path=/run/case/workspace/result.md",
        ),
        pytest.param(".opencode", False, id="path=.opencode"),
        pytest.param(
            ".opencode/opencode.json", False, id="path=.opencode/opencode.json"
        ),
        pytest.param(
            ".opencode/skills/my-skill/SKILL.md",
            False,
            id="path=.opencode/skills/my-skill/SKILL.md",
        ),
        pytest.param("AGENTS.md", False, id="path=AGENTS.md"),
        pytest.param("CLAUDE.md", False, id="path=CLAUDE.md"),
        pytest.param("opencode.json", False, id="path=opencode.json"),
        pytest.param("opencode.jsonc", False, id="path=opencode.jsonc"),
        pytest.param(
            "/run/case/workspace/.opencode/opencode.json",
            False,
            id="path=/run/case/workspace/.opencode/opencode.json",
        ),
        pytest.param(
            "/run/case/workspace/AGENTS.md",
            False,
            id="path=/run/case/workspace/AGENTS.md",
        ),
        pytest.param("../outside.txt", False, id="path=../outside.txt"),
        pytest.param("../original", False, id="path=../original"),
        pytest.param("../original/input.txt", False, id="path=../original/input.txt"),
        pytest.param("/etc/passwd", False, id="path=/etc/passwd"),
        pytest.param("/run/case/outside.txt", False, id="path=/run/case/outside.txt"),
        pytest.param("/run/case/original", False, id="path=/run/case/original"),
        pytest.param(
            "/run/case/original/input.txt",
            False,
            id="path=/run/case/original/input.txt",
        ),
    ],
)
def test_edits_workspace_files_except_protected_harness_paths(path, allowed) -> None:
    profile = target_profile(Path("/run/case/workspace"), "my-skill")

    assert profile.allows("edit", path) is allowed


def test_allows_search_and_only_the_target_skill() -> None:
    profile = target_profile(Path("/run/case/workspace"), "my-skill")

    assert profile.allows("glob", "input.txt")
    assert profile.allows("glob", "../outside.txt")
    assert profile.allows("grep", ".")
    assert profile.allows("skill", "my-skill")
    assert not profile.allows("skill", "other-skill")
    assert not profile.allows("bash", "input.txt")


def test_denies_subagents_other_than_the_target_role() -> None:
    profile = target_profile(Path("/run/case/workspace"), "my-skill")

    assert not profile.allows("subagent", "general")
    assert not profile.allows("subagent", "explore")
    assert not profile.allows("subagent", "other-skill")


def test_prepare_case_returns_a_prepared_target_role(
    skill_dir, write_case, layout_run_root, run_layout, planned_repeat
) -> None:
    write_case(
        prompt="Summarize the invoice.",
        assertions={"output-states-total": "The output states the total."},
    )
    layout_run_root.mkdir()
    layout = run_layout.case(planned_repeat())
    suite = load_suite(skill_dir)

    role = prepare_case(suite, suite.cases[0], layout)

    assert isinstance(role, opencode_adapter.Role)
    assert role.agent_name.startswith("output-eval-target-")
    assert role.working_directory == layout.workspace
    config = json.loads(
        (layout.workspace / ".opencode" / "opencode.json").read_text(encoding="utf-8")
    )
    assert set(config["agents"]) == {role.agent_name}
    assert {
        "action": "subagent",
        "resource": role.agent_name,
        "effect": "allow",
    } in config["agents"][role.agent_name]["permissions"]
    assert layout.original_workspace.is_dir()
    assert list(layout.original_workspace.iterdir()) == []


def test_prepare_case_populates_the_original_workspace_from_fixture_sources(
    skill_dir, write_case, layout_run_root, run_layout, planned_repeat
) -> None:
    case = write_case(
        prompt="Summarize the invoice.",
        files={"input/invoice.txt": "docs/nested/invoice.txt"},
        assertions={"output-states-total": "The output states the total."},
    )
    fixtures = case / "files"
    source = fixtures / "input" / "invoice.txt"
    source.parent.mkdir(parents=True)
    source.write_text("Total: 42\n", encoding="utf-8")
    source.chmod(0o640)
    layout_run_root.mkdir()
    layout = run_layout.case(planned_repeat())
    suite = load_suite(skill_dir)

    prepare_case(suite, suite.cases[0], layout)

    original = layout.original_workspace
    assert sorted(
        path.relative_to(original).as_posix()
        for path in original.rglob("*")
        if path.is_file()
    ) == ["docs/nested/invoice.txt"]
    destination = original / "docs" / "nested" / "invoice.txt"
    assert destination.read_text(encoding="utf-8") == "Total: 42\n"
    assert stat.S_IMODE(destination.stat().st_mode) == 0o640
    assert stat.S_IMODE(source.stat().st_mode) == 0o640
    assert source.read_text(encoding="utf-8") == "Total: 42\n"
    assert not (original / ".opencode").exists()


def test_prepare_case_wraps_target_filesystem_failure(
    skill_dir, write_case, layout_run_root, run_layout, planned_repeat
) -> None:
    case = write_case(
        prompt="Summarize the invoice.",
        assertions={"output-states-total": "The output states the total."},
    )
    layout_run_root.mkdir()
    layout = run_layout.case(planned_repeat())
    suite = load_suite(skill_dir)
    (case / "assertion.json").unlink()

    with pytest.raises(EvaluationError) as caught:
        prepare_case(suite, suite.cases[0], layout)

    assert isinstance(caught.value.__cause__, FileNotFoundError)
