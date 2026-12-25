"""Tests for the validate command, driven through the CLI."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

JsonPayload = str | dict[str, Any] | list[Any]


def valid_cases() -> dict[str, Any]:
    return {
        "competitors": {
            "translate-document": "Translate a document into another language.",
            "diagnose-build-failure": "Diagnose and explain build or CI failures.",
        },
        "cases": {
            "direct-request": {
                "prompt": "Summarize this document for me.",
                "expect": True,
                "available": ["translate-document"],
            },
            "indirect-request": {
                "prompt": "I have a pile of notes and need the key points pulled out.",
                "expect": True,
                "available": ["translate-document"],
            },
            "near-miss-phrasing": {
                "prompt": "Turn these paragraphs into a short overview.",
                "expect": True,
                "available": ["translate-document"],
            },
            "adjacent-task": {
                "prompt": "Translate this document into French.",
                "expect": False,
                "available": ["translate-document"],
            },
            "out-of-scope-keyword": {
                "prompt": "Summarize why the build failed.",
                "expect": False,
                "available": ["diagnose-build-failure"],
            },
            "too-vague": {
                "prompt": "Can you help me with this?",
                "expect": False,
                "available": ["translate-document"],
            },
        },
    }


def assert_skill_passes(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    write_cases(valid_cases())
    result = run_cli("validate", skill)

    assert result.returncode == 0, result.stderr
    assert "Skill: my-skill" in result.stdout


def assert_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
    cases: JsonPayload,
    *message_parts: str,
) -> None:
    case_path = write_cases(cases)
    result = run_cli("validate", skill, "--cases", case_path)

    assert result.returncode == 2, result.stdout
    for part in message_parts:
        assert part in result.stderr


def assert_skill_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
    skill: Path,
    *message_parts: str,
) -> None:
    case_path = write_cases(valid_cases(), tmp_path / "cases.json")
    result = run_cli("validate", skill, "--cases", case_path)

    assert result.returncode == 2, result.stdout
    for part in message_parts:
        assert part in result.stderr


# ValidateSuccessTest


def test_literal_block_description_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: |\n"
        "  Summarize documents and pull out the key points.\n"
        "  Use when the user has a pile of notes."
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_folded_block_description_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: >\n"
        "  Summarize documents and pull out the key points.\n"
        "  Use when the user has a pile of notes."
    )

    assert_skill_passes(run_cli, skill, write_cases)


@pytest.mark.parametrize(
    "quote",
    [
        pytest.param('"', id='quote="'),
        pytest.param("'", id="quote='"),
    ],
)
def test_quoted_description_is_accepted(
    quote: str,
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        f"description: {quote}Summarize documents: pull out the key points.{quote}"
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_plain_multiline_description_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "  Use when the user has a pile of notes."
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_quoted_multiline_description_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        'description: "Summarize documents and pull out the key points.\n'
        '  Use when the user has a pile of notes."'
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_indented_block_description_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: |2\n"
        "  Summarize documents and pull out the key points."
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_disable_model_invocation_false_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "disable-model-invocation: false"
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_metadata_autoinvoke_true_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "metadata:\n"
        "  opencode/autoinvoke: true"
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_unrelated_metadata_is_accepted(
    write_skill: Callable[..., Path],
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "metadata:\n"
        "  credits:\n"
        "    author: Someone\n"
        "    opencode/autoinvoke: false"
    )

    assert_skill_passes(run_cli, skill, write_cases)


def test_valid_case_file_prints_summary(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    cases = write_cases(valid_cases(), tmp_path / "elsewhere" / "cases.json")

    result = run_cli("validate", skill, "--cases", cases)

    assert result.returncode == 0, result.stderr
    assert "Skill: my-skill" in result.stdout
    assert f"Case file: {cases}" in result.stdout
    assert "Positive: 3" in result.stdout
    assert "Negative: 3" in result.stdout


def test_default_case_path_is_colocated_with_skill(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    cases = write_cases(valid_cases())

    result = run_cli("validate", skill)

    assert result.returncode == 0, result.stderr
    assert str(cases) in result.stdout
    assert "Positive: 3" in result.stdout
    assert "Negative: 3" in result.stdout


def test_explicit_case_path_may_be_outside_the_repository_layout(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    cases = write_cases(valid_cases(), tmp_path / "nested" / "other.json")

    result = run_cli("validate", skill, "--cases", cases)

    assert result.returncode == 0, result.stderr
    assert str(cases) in result.stdout


def test_validation_never_launches_opencode(
    marker_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    write_cases(valid_cases())

    result = run_cli("validate", skill)

    assert result.returncode == 0, result.stderr
    assert not marker_path.exists(), "validation launched OpenCode"


def test_rejected_validation_never_launches_opencode(
    marker_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    write_cases("{ not json")

    result = run_cli("validate", skill)

    assert result.returncode == 2, result.stdout
    assert not marker_path.exists(), "validation launched OpenCode"


def test_ineligible_skill_rejection_never_launches_opencode(
    marker_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    (skill / "SKILL.md").unlink()
    write_cases(valid_cases())

    result = run_cli("validate", skill)

    assert result.returncode == 2, result.stdout
    assert not marker_path.exists(), "validation launched OpenCode"


# ValidateRejectionTest


def test_missing_skill_directory_is_rejected(
    tmp_path: Path,
    skill_dir: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_cases: Callable[..., Path],
) -> None:
    missing = skill_dir.parent / "missing-skill"

    assert_skill_rejected(
        tmp_path, run_cli, write_cases, missing, "skill directory", str(missing)
    )


def test_missing_skill_manifest_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    (skill / "SKILL.md").unlink()

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "SKILL.md")


def test_non_kebab_case_skill_directory_is_rejected(
    tmp_path: Path,
    repo_dir: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(directory=repo_dir / "src" / "My_Skill")

    assert_skill_rejected(
        tmp_path, run_cli, write_cases, skill, "My_Skill", "kebab-case"
    )


def test_missing_frontmatter_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    (skill / "SKILL.md").write_text("# My Skill\n", encoding="utf-8")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "frontmatter")


def test_unterminated_frontmatter_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    (skill / "SKILL.md").write_text(
        "---\nname: my-skill\ndescription: Summarize documents.\n",
        encoding="utf-8",
    )

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "frontmatter")


def test_missing_description_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill("name: my-skill\ncompatibility: none")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


def test_empty_description_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill("name: my-skill\ndescription:")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


@pytest.mark.parametrize(
    "value",
    ['""', "''"],
    ids=['value=""', "value=''"],
)
def test_quoted_empty_description_is_rejected(
    value: str,
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(f"name: my-skill\ndescription: {value}")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


def test_escaped_whitespace_description_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill('name: my-skill\ndescription: "\\n"')

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


def test_whitespace_only_block_description_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill("name: my-skill\ndescription: |\n   ")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


def test_non_utf8_skill_manifest_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    (skill / "SKILL.md").write_bytes(b"\xff\xfe")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "UTF-8")


def test_disable_model_invocation_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "disable-model-invocation: true"
    )

    assert_skill_rejected(
        tmp_path,
        run_cli,
        write_cases,
        skill,
        "disable-model-invocation",
        "model invocation",
    )


def test_quoted_disable_model_invocation_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        'disable-model-invocation: "true"'
    )

    assert_skill_rejected(
        tmp_path,
        run_cli,
        write_cases,
        skill,
        "disable-model-invocation",
        "model invocation",
    )


def test_metadata_autoinvoke_false_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "metadata:\n"
        "  opencode/autoinvoke: false"
    )

    assert_skill_rejected(
        tmp_path,
        run_cli,
        write_cases,
        skill,
        "metadata.opencode/autoinvoke",
        "model invocation",
    )


def test_quoted_metadata_autoinvoke_false_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "metadata:\n"
        '  "opencode/autoinvoke": "false"'
    )

    assert_skill_rejected(
        tmp_path,
        run_cli,
        write_cases,
        skill,
        "metadata.opencode/autoinvoke",
        "model invocation",
    )


def test_flow_metadata_is_rejected_as_unsupported(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(
        "name: my-skill\n"
        "description: Summarize documents and pull out the key points.\n"
        "metadata: { opencode/autoinvoke: false }"
    )

    assert_skill_rejected(
        tmp_path, run_cli, write_cases, skill, "metadata", "block syntax"
    )


def test_whitespace_only_indented_block_description_is_rejected(
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill("name: my-skill\ndescription: |2\n  ")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


@pytest.mark.parametrize(
    "value",
    ["false", "42", "[]", "{}"],
    ids=["value=false", "value=42", "value=[]", "value={}"],
)
def test_non_string_description_is_rejected(
    value: str,
    tmp_path: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    write_skill: Callable[..., Path],
    write_cases: Callable[..., Path],
) -> None:
    skill = write_skill(f"name: my-skill\ndescription: {value}")

    assert_skill_rejected(tmp_path, run_cli, write_cases, skill, "description")


def test_missing_default_case_file_reports_computed_path_and_hint(
    default_cases: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
) -> None:
    result = run_cli("validate", skill)

    assert result.returncode == 2
    assert str(default_cases) in result.stderr
    assert "--cases" in result.stderr


def test_repo_level_case_file_is_not_used(
    default_cases: Path,
    repo_dir: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
) -> None:
    old_path = repo_dir / "tests" / "my-skill" / "description-trigger.json"
    old_path.parent.mkdir(parents=True)
    old_path.write_text(json.dumps(valid_cases()), encoding="utf-8")

    result = run_cli("validate", skill)

    assert result.returncode == 2
    assert str(default_cases) in result.stderr


def test_invalid_json_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    assert_rejected(run_cli, skill, write_cases, "{ not json", "invalid JSON")


def test_non_utf8_case_file_is_rejected(
    default_cases: Path,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
) -> None:
    case_path = default_cases
    case_path.parent.mkdir(parents=True)
    case_path.write_bytes(b"\xff\xfe")

    result = run_cli("validate", skill, "--cases", case_path)

    assert result.returncode == 2
    assert "UTF-8" in result.stderr


def test_case_file_must_be_a_json_object(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    assert_rejected(run_cli, skill, write_cases, [], "JSON object")


def test_old_top_level_case_map_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    old_document = {
        "direct-request": {"prompt": "Summarize this document.", "expect": True},
    }

    assert_rejected(
        run_cli, skill, write_cases, old_document, "missing", "competitors", "cases"
    )


def test_missing_competitors_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    del document["competitors"]

    assert_rejected(run_cli, skill, write_cases, document, "missing", "competitors")


def test_missing_cases_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    del document["cases"]

    assert_rejected(run_cli, skill, write_cases, document, "missing", "cases")


def test_unknown_top_level_field_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["notes"] = "not part of the schema"

    assert_rejected(run_cli, skill, write_cases, document, "unknown", "notes")


def test_competitors_must_be_an_object(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["competitors"] = []

    assert_rejected(run_cli, skill, write_cases, document, "competitors", "object")


def test_cases_must_be_an_object(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"] = []

    assert_rejected(run_cli, skill, write_cases, document, "cases", "object")


def test_invalid_competitor_name_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["competitors"]["Bad_Name"] = "Not a kebab-case name."

    assert_rejected(run_cli, skill, write_cases, document, "Bad_Name", "kebab-case")


def test_competitor_named_after_target_skill_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["competitors"]["my-skill"] = "Imitates the target skill."

    assert_rejected(run_cli, skill, write_cases, document, "my-skill", "target skill")


@pytest.mark.parametrize(
    "description",
    ["", "   "],
    ids=["description=''", "description='   '"],
)
def test_empty_competitor_description_is_rejected(
    description: str,
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["competitors"]["translate-document"] = description

    assert_rejected(
        run_cli,
        skill,
        write_cases,
        document,
        "translate-document",
        "description",
        "empty",
    )


def test_non_string_competitor_description_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["competitors"]["translate-document"] = 42

    assert_rejected(
        run_cli,
        skill,
        write_cases,
        document,
        "translate-document",
        "description",
        "string",
    )


def test_unused_competitor_definition_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["competitors"]["unused-competitor"] = "Never selected by a case."

    assert_rejected(
        run_cli, skill, write_cases, document, "unused", "unused-competitor"
    )


def test_duplicate_competitor_name_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    assert_rejected(
        run_cli,
        skill,
        write_cases,
        (
            '{"competitors": {"translate-document": "One.",'
            ' "translate-document": "Two."},'
            ' "cases": {"direct-request": {"prompt": "One", "expect": true,'
            ' "available": ["translate-document"]}}}'
        ),
        "duplicate key",
        "translate-document",
    )


def test_case_must_be_an_object(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = "Summarize this document for me."

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "must be an object"
    )


def test_missing_prompt_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "expect": True,
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "missing", "prompt"
    )


def test_missing_expect_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": "Summarize this document for me.",
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "missing", "expect"
    )


def test_missing_available_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": "Summarize this document for me.",
        "expect": True,
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "missing", "available"
    )


def test_empty_prompt_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": "",
        "expect": True,
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "prompt", "empty"
    )


def test_whitespace_only_prompt_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": "   ",
        "expect": True,
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "prompt", "empty"
    )


def test_non_string_prompt_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": 42,
        "expect": True,
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "prompt", "string"
    )


def test_non_boolean_expect_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": "Summarize this document for me.",
        "expect": "true",
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "expect", "boolean"
    )


def test_non_array_available_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"]["available"] = "translate-document"

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "available", "array"
    )


def test_empty_available_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"]["available"] = []

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "available", "empty"
    )


def test_non_string_available_entry_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"]["available"] = [42]

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "available", "string"
    )


def test_duplicate_available_entry_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"]["available"] = [
        "translate-document",
        "translate-document",
    ]

    assert_rejected(
        run_cli,
        skill,
        write_cases,
        document,
        "direct-request",
        "available",
        "duplicate",
        "translate-document",
    )


def test_unknown_available_reference_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"]["available"] = ["unknown-skill"]

    assert_rejected(
        run_cli,
        skill,
        write_cases,
        document,
        "direct-request",
        "available",
        "unknown",
        "unknown-skill",
    )


def test_target_named_in_available_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"]["available"] = ["my-skill"]

    assert_rejected(
        run_cli,
        skill,
        write_cases,
        document,
        "direct-request",
        "available",
        "target skill",
        "my-skill",
    )


def test_non_kebab_case_id_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["Direct_Request"] = {
        "prompt": "Summarize this document for me.",
        "expect": True,
        "available": ["translate-document"],
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "Direct_Request", "kebab-case"
    )


def test_unknown_field_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["direct-request"] = {
        "prompt": "Summarize this document for me.",
        "expect": True,
        "available": ["translate-document"],
        "notes": "not part of the schema",
    }

    assert_rejected(
        run_cli, skill, write_cases, document, "direct-request", "unknown", "notes"
    )


def test_duplicate_case_id_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    assert_rejected(
        run_cli,
        skill,
        write_cases,
        (
            '{"competitors": {"translate-document": "Translate."},'
            ' "cases": {'
            ' "direct-request": {"prompt": "One", "expect": true,'
            ' "available": ["translate-document"]},'
            ' "direct-request": {"prompt": "Two", "expect": false,'
            ' "available": ["translate-document"]}}}'
        ),
        "duplicate key",
        "direct-request",
    )


def test_duplicate_field_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    assert_rejected(
        run_cli,
        skill,
        write_cases,
        (
            '{"competitors": {"translate-document": "Translate."},'
            ' "cases": {"direct-request": {"prompt": "One",'
            ' "prompt": "Two", "expect": true,'
            ' "available": ["translate-document"]}}}'
        ),
        "duplicate key",
        "prompt",
    )


def test_fewer_than_three_positive_cases_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["near-miss-phrasing"]["expect"] = False

    assert_rejected(run_cli, skill, write_cases, document, "at least 3", "expect: true")


def test_fewer_than_three_negative_cases_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    document = valid_cases()
    document["cases"]["too-vague"]["expect"] = True

    assert_rejected(
        run_cli, skill, write_cases, document, "at least 3", "expect: false"
    )


def test_second_skill_directory_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    write_cases(valid_cases())

    result = run_cli("validate", skill, skill)

    assert result.returncode == 2
    assert "unrecognized arguments" in result.stderr


def test_repository_wide_flag_is_rejected(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    write_cases: Callable[..., Path],
) -> None:
    write_cases(valid_cases())

    result = run_cli("validate", "--all", skill)

    assert result.returncode == 2
    assert "unrecognized arguments" in result.stderr
