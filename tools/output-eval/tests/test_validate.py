"""Tests for the validate command, driven through the CLI."""

from __future__ import annotations

import json
import os

import pytest


def test_valid_suite_prints_summary(write_case, skill_dir, validate_cli) -> None:
    write_case()

    result = validate_cli("validate", skill_dir)

    assert result.returncode == 0, result.stderr
    assert "Skill: my-skill" in result.stdout
    assert "Cases: 1" in result.stdout
    assert "Assertions: 1" in result.stdout
    assert "Fixtures: 0" in result.stdout


def test_summary_counts_cases_assertions_and_fixtures(
    write_case, write_fixture, skill_dir, validate_cli
) -> None:
    first = write_case(files={"invoice.txt": "invoice.txt", "notes.md": "notes.md"})
    write_fixture(first, "invoice.txt")
    write_fixture(first, "notes.md")
    second = write_case(
        "summarize-second-invoice",
        prompt="Summarize the invoice in second.txt.",
        files={"second.txt": "input/second.txt"},
        assertions={
            "output-states-total": "The output states the invoice total.",
            "output-names-vendor": "The output names the vendor.",
        },
    )
    write_fixture(second, "second.txt")

    result = validate_cli("validate", skill_dir)

    assert result.returncode == 0, result.stderr
    assert "Cases: 2" in result.stdout
    assert "Assertions: 3" in result.stdout
    assert "Fixtures: 3" in result.stdout


def test_loose_files_in_tests_are_ignored(write_case, skill_dir, validate_cli) -> None:
    write_case()
    (skill_dir / "tests" / "description-trigger.json").write_text(
        "{}", encoding="utf-8"
    )
    (skill_dir / "tests" / "README.md").write_text(
        "Case data lives in directories.\n", encoding="utf-8"
    )

    result = validate_cli("validate", skill_dir)

    assert result.returncode == 0, result.stderr
    assert "Cases: 1" in result.stdout


def test_reserved_names_below_the_workspace_root_are_allowed(
    write_case, write_fixture, skill_dir, validate_cli
) -> None:
    case = write_case(
        files={
            "input.txt": "docs/AGENTS.md",
            "config.json": "docs/opencode.json",
            "notes.txt": "docs/CLAUDE.md",
        }
    )
    write_fixture(case, "input.txt")
    write_fixture(case, "config.json")
    write_fixture(case, "notes.txt")

    result = validate_cli("validate", skill_dir)

    assert result.returncode == 0, result.stderr
    assert "Fixtures: 3" in result.stdout


def test_unlisted_fixture_files_are_ignored(
    write_case, write_fixture, skill_dir, validate_cli
) -> None:
    case = write_case(files={"vendor/input.txt": "docs/input.txt"})
    write_fixture(case, "vendor/input.txt")
    write_fixture(case, "unused.txt")

    result = validate_cli("validate", skill_dir)

    assert result.returncode == 0, result.stderr
    assert "Fixtures: 1" in result.stdout


def test_cases_option_reads_cases_from_another_directory(
    temp_dir, write_case, skill_dir, validate_cli
) -> None:
    cases = temp_dir / "external" / "cases"
    write_case(root=cases)

    result = validate_cli("validate", skill_dir, "--cases", cases)

    assert result.returncode == 0, result.stderr
    assert "Cases: 1" in result.stdout


def test_cases_option_ignores_the_skill_tests_directory(
    temp_dir, write_case, skill_dir, validate_cli
) -> None:
    (skill_dir / "tests" / "broken").mkdir()
    cases = temp_dir / "external" / "cases"
    write_case(root=cases)

    result = validate_cli("validate", skill_dir, "--cases", cases)

    assert result.returncode == 0, result.stderr
    assert "Cases: 1" in result.stdout


def test_relative_cases_path_is_resolved_from_the_working_directory(
    temp_dir, write_case, skill_dir, validate_cli
) -> None:
    write_case(root=temp_dir / "external-cases")

    result = validate_cli("validate", skill_dir, "--cases", "external-cases")

    assert result.returncode == 0, result.stderr
    assert "Cases: 1" in result.stdout


def test_skill_without_tests_directory_validates_with_cases_option(
    temp_dir, write_case, skill_dir, validate_cli
) -> None:
    (skill_dir / "tests").rmdir()
    cases = temp_dir / "external" / "cases"
    write_case(root=cases)

    result = validate_cli("validate", skill_dir, "--cases", cases)

    assert result.returncode == 0, result.stderr
    assert "Cases: 1" in result.stdout


def test_validation_never_launches_opencode(
    write_case,
    skill_dir,
    opencode_marker,
    fake_opencode_env,
    validate_cli,
) -> None:
    write_case()

    result = validate_cli("validate", skill_dir, env=fake_opencode_env)

    assert result.returncode == 0, result.stderr
    assert not opencode_marker.exists(), "validation launched OpenCode"


def test_missing_skill_directory_is_rejected(temp_dir, assert_rejected) -> None:
    missing = temp_dir / "repo" / "src" / "missing-skill"

    assert_rejected("skill directory not found", "missing-skill", skill=missing)


def test_missing_skill_manifest_is_rejected(skill_dir, assert_rejected) -> None:
    (skill_dir / "SKILL.md").unlink()

    assert_rejected("SKILL.md")


def test_skill_manifest_directory_is_rejected(skill_dir, assert_rejected) -> None:
    (skill_dir / "SKILL.md").unlink()
    (skill_dir / "SKILL.md").mkdir()

    assert_rejected("SKILL.md")


def test_missing_spec_is_rejected(skill_dir, assert_rejected) -> None:
    (skill_dir / "SPEC.md").unlink()

    assert_rejected("SPEC.md")


def test_missing_tests_directory_is_rejected(skill_dir, assert_rejected) -> None:
    (skill_dir / "tests").rmdir()

    assert_rejected("no output-eval cases", "tests")


def test_tests_path_that_is_a_file_is_rejected(skill_dir, assert_rejected) -> None:
    (skill_dir / "tests").rmdir()
    (skill_dir / "tests").write_text("not a directory\n", encoding="utf-8")

    assert_rejected("tests", "must be a directory")


def test_tests_directory_without_case_directories_is_rejected(
    skill_dir, assert_rejected
) -> None:
    (skill_dir / "tests" / "description-trigger.json").write_text(
        "{}", encoding="utf-8"
    )

    assert_rejected("no output-eval cases")


def test_missing_default_tests_directory_suggests_the_cases_option(
    skill_dir, assert_rejected
) -> None:
    (skill_dir / "tests").rmdir()

    assert_rejected("--cases")


def test_missing_cases_directory_is_rejected(temp_dir, assert_rejected) -> None:
    cases = temp_dir / "missing-cases"

    assert_rejected("no output-eval cases", str(cases), cases=cases)


def test_cases_path_that_is_a_file_is_rejected(temp_dir, assert_rejected) -> None:
    cases = temp_dir / "cases.txt"
    cases.write_text("not a directory\n", encoding="utf-8")

    assert_rejected("must be a directory", cases=cases)


def test_cases_option_still_requires_the_spec(
    temp_dir, write_case, skill_dir, assert_rejected
) -> None:
    (skill_dir / "SPEC.md").unlink()
    cases = temp_dir / "external" / "cases"
    write_case(root=cases)

    assert_rejected("SPEC.md", cases=cases)


def test_defective_case_under_cases_option_is_rejected(
    temp_dir, assert_rejected
) -> None:
    cases = temp_dir / "external" / "cases"
    (cases / "broken").mkdir(parents=True)

    assert_rejected("broken", "missing eval.json", cases=cases)


def test_non_kebab_case_case_directory_is_rejected(skill_dir, assert_rejected) -> None:
    (skill_dir / "tests" / "Bad_Case").mkdir()

    assert_rejected("Bad_Case", "kebab-case")


def test_missing_eval_file_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "eval.json").unlink()

    assert_rejected("summarize-invoice", "missing eval.json")


def test_missing_assertion_file_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "assertion.json").unlink()

    assert_rejected("summarize-invoice", "missing assertion.json")


def test_unknown_case_file_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "notes.txt").write_text("stale\n", encoding="utf-8")

    assert_rejected("summarize-invoice", "unknown file", "notes.txt")


def test_unknown_case_directory_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "output").mkdir()

    assert_rejected("summarize-invoice", "unknown file", "output")


def test_fixture_path_that_is_a_file_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "files").write_text("not a directory\n", encoding="utf-8")

    assert_rejected("summarize-invoice", "files", "must be a directory")


def test_symlinked_fixture_directory_is_rejected(
    temp_dir, write_case, assert_rejected
) -> None:
    case = write_case()
    real = temp_dir / "real-files"
    real.mkdir()
    os.symlink(real, case / "files")

    assert_rejected("summarize-invoice", "files", "must be a directory")


def test_malformed_case_is_not_skipped_when_another_case_is_valid(
    write_case, skill_dir, assert_rejected
) -> None:
    write_case()
    (skill_dir / "tests" / "broken").mkdir()

    assert_rejected("broken", "missing eval.json")


def test_rejected_validation_never_launches_opencode(
    skill_dir, opencode_marker, fake_opencode_env, validate_cli
) -> None:
    result = validate_cli("validate", skill_dir, env=fake_opencode_env)

    assert result.returncode == 2, result.stdout
    assert not opencode_marker.exists(), "validation launched OpenCode"


def test_invalid_json_is_rejected(write_case, write_raw, assert_rejected) -> None:
    case = write_case()
    write_raw(case / "eval.json", "{ not json")

    assert_rejected("summarize-invoice", "eval.json", "invalid JSON")


@pytest.mark.parametrize(
    ("name", "constant"),
    [
        pytest.param("nan", "NaN", id="constant=NaN"),
        pytest.param("infinity", "Infinity", id="constant=Infinity"),
    ],
)
def test_non_standard_json_constants_are_rejected(
    name, constant, write_case, write_raw, assert_rejected
) -> None:
    case = write_case(name)
    write_raw(
        case / "eval.json",
        f'{{"prompt": {constant}, "files": {{}}}}',
    )

    assert_rejected("eval.json", "invalid JSON", constant)


def test_non_utf8_eval_file_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "eval.json").write_bytes(b"\xff\xfe")

    assert_rejected("summarize-invoice", "eval.json", "UTF-8")


def test_eval_document_must_be_an_object(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(case / "eval.json", ["not", "an", "object"])

    assert_rejected("summarize-invoice", "eval.json", "JSON object")


def test_missing_prompt_is_rejected(write_case, write_raw, assert_rejected) -> None:
    case = write_case()
    write_raw(case / "eval.json", {"files": {}})

    assert_rejected("summarize-invoice", "missing", "prompt")


def test_missing_files_field_is_rejected(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(case / "eval.json", {"prompt": "Summarize input.txt."})

    assert_rejected("summarize-invoice", "missing", "files")


def test_unknown_eval_field_is_rejected(write_case, write_raw, assert_rejected) -> None:
    case = write_case()
    write_raw(
        case / "eval.json",
        {"prompt": "Summarize input.txt.", "files": {}, "notes": "typo"},
    )

    assert_rejected("summarize-invoice", "unknown", "notes")


def test_duplicate_prompt_key_is_rejected(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(
        case / "eval.json",
        '{"prompt": "One", "prompt": "Two", "files": {}}',
    )

    assert_rejected("summarize-invoice", "duplicate key", "prompt")


def test_duplicate_files_key_is_rejected(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(
        case / "eval.json",
        '{"prompt": "Summarize input.txt.",'
        ' "files": {"input.txt": "input.txt", "input.txt": "other.txt"}}',
    )

    assert_rejected("summarize-invoice", "duplicate key", "input.txt")


def test_non_string_prompt_is_rejected(write_case, write_raw, assert_rejected) -> None:
    case = write_case()
    write_raw(case / "eval.json", {"prompt": 42, "files": {}})

    assert_rejected("summarize-invoice", "prompt", "string")


def test_empty_prompt_is_rejected(write_case, write_raw, assert_rejected) -> None:
    case = write_case()
    write_raw(case / "eval.json", {"prompt": "", "files": {}})

    assert_rejected("summarize-invoice", "prompt", "empty")


def test_whitespace_only_prompt_is_rejected(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(case / "eval.json", {"prompt": "   \n", "files": {}})

    assert_rejected("summarize-invoice", "prompt", "empty")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        pytest.param("case-array", [], id="value=[]"),
        pytest.param("case-string", "input.txt", id="value=input.txt"),
        pytest.param("case-null", None, id="value=None"),
        pytest.param("case-number", 42, id="value=42"),
    ],
)
def test_non_object_files_field_is_rejected(
    name, value, write_case, write_raw, assert_rejected
) -> None:
    case = write_case(name)
    write_raw(
        case / "eval.json",
        {"prompt": "Summarize input.txt.", "files": value},
    )

    assert_rejected("files", "object")


def test_missing_fixture_source_is_rejected(assert_fixture_rejected) -> None:
    assert_fixture_rejected(
        {"input.txt": "input.txt"},
        "fixture source not found",
        "files/input.txt",
    )


def test_fixture_directory_without_the_mapped_source_is_rejected(
    write_case, write_fixture, assert_rejected
) -> None:
    case = write_case(files={"input.txt": "input.txt"})
    write_fixture(case, "unused.txt")

    assert_rejected("fixture source not found", "files/input.txt")


def test_fixture_source_directory_is_rejected(write_case, assert_rejected) -> None:
    case = write_case(files={"nested": "nested"})
    (case / "files" / "nested").mkdir(parents=True)

    assert_rejected(
        "summarize-invoice",
        "fixture source is not a regular file",
        "files/nested",
    )


def test_absolute_fixture_source_is_rejected(assert_fixture_rejected) -> None:
    assert_fixture_rejected(
        {"/etc/passwd": "input.txt"},
        "fixture source",
        "/etc/passwd",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(".", id="source=."),
        pytest.param("./input.txt", id="source=./input.txt"),
        pytest.param("nested/./input.txt", id="source=nested/./input.txt"),
    ],
)
def test_dot_fixture_source_is_rejected(source, assert_fixture_rejected) -> None:
    assert_fixture_rejected(
        {source: "input.txt"},
        "fixture source",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("..", id="source=.."),
        pytest.param("../secret.txt", id="source=../secret.txt"),
        pytest.param("nested/../input.txt", id="source=nested/../input.txt"),
    ],
)
def test_parent_fixture_source_is_rejected(source, assert_fixture_rejected) -> None:
    assert_fixture_rejected(
        {source: "input.txt"},
        "fixture source",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("", id="source="),
        pytest.param("nested//input.txt", id="source=nested//input.txt"),
        pytest.param("nested/", id="source=nested/"),
    ],
)
def test_empty_or_repeated_separator_fixture_source_is_rejected(
    source, assert_fixture_rejected
) -> None:
    assert_fixture_rejected(
        {source: "input.txt"},
        "fixture source",
        "canonical relative path",
    )


def test_symlinked_fixture_source_is_rejected(write_case, assert_rejected) -> None:
    case = write_case(files={"link.txt": "input.txt"})
    (case / "files").mkdir()
    (case / "files" / "real.txt").write_text("fixture\n", encoding="utf-8")
    os.symlink("real.txt", case / "files" / "link.txt")

    assert_rejected(
        "summarize-invoice",
        "fixture source is a symlink",
        "files/link.txt",
    )


def test_fixture_source_through_symlinked_parent_is_rejected(
    temp_dir, write_case, assert_rejected
) -> None:
    case = write_case(files={"vendor/input.txt": "input.txt"})
    outside = temp_dir / "outside"
    outside.mkdir()
    (outside / "input.txt").write_text("fixture\n", encoding="utf-8")
    (case / "files").mkdir()
    os.symlink(outside, case / "files" / "vendor")

    assert_rejected(
        "summarize-invoice",
        "fixture source is a symlink",
        "files/vendor/input.txt",
    )


def test_absolute_fixture_destination_is_rejected(
    assert_fixture_rejected,
) -> None:
    assert_fixture_rejected(
        {"input.txt": "/tmp/escape.txt"},
        "fixture destination",
        "/tmp/escape.txt",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param(".", id="destination=."),
        pytest.param("./input.txt", id="destination=./input.txt"),
        pytest.param("docs/./input.txt", id="destination=docs/./input.txt"),
    ],
)
def test_dot_fixture_destination_is_rejected(
    destination, assert_fixture_rejected
) -> None:
    assert_fixture_rejected(
        {"input.txt": destination},
        "fixture destination",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("..", id="destination=.."),
        pytest.param("../escape.txt", id="destination=../escape.txt"),
        pytest.param("docs/../escape.txt", id="destination=docs/../escape.txt"),
    ],
)
def test_parent_fixture_destination_is_rejected(
    destination, assert_fixture_rejected
) -> None:
    assert_fixture_rejected(
        {"input.txt": destination},
        "fixture destination",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("", id="destination="),
        pytest.param("docs//input.txt", id="destination=docs//input.txt"),
        pytest.param("docs/", id="destination=docs/"),
    ],
)
def test_empty_or_repeated_separator_fixture_destination_is_rejected(
    destination, assert_fixture_rejected
) -> None:
    assert_fixture_rejected(
        {"input.txt": destination},
        "fixture destination",
        "canonical relative path",
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param(42, id="destination=42"),
        pytest.param(None, id="destination=None"),
        pytest.param(["input.txt"], id="destination=['input.txt']"),
        pytest.param(
            {"path": "input.txt"},
            id="destination={'path': 'input.txt'}",
        ),
    ],
)
def test_non_string_fixture_destination_is_rejected(
    destination, assert_fixture_rejected
) -> None:
    assert_fixture_rejected(
        {"input.txt": destination},
        "files destination",
        "input.txt",
        "must be a string",
    )


@pytest.mark.parametrize(
    "destination",
    [
        pytest.param("opencode.json", id="destination=opencode.json"),
        pytest.param("opencode.jsonc", id="destination=opencode.jsonc"),
        pytest.param(".opencode", id="destination=.opencode"),
        pytest.param(
            ".opencode/agents/target.json",
            id="destination=.opencode/agents/target.json",
        ),
        pytest.param("AGENTS.md", id="destination=AGENTS.md"),
        pytest.param("CLAUDE.md", id="destination=CLAUDE.md"),
    ],
)
def test_reserved_fixture_destinations_are_rejected(
    destination, assert_fixture_rejected
) -> None:
    assert_fixture_rejected(
        {"input.txt": destination},
        "fixture destination is reserved",
        destination,
    )


def test_duplicate_fixture_destinations_are_rejected(
    write_case, write_fixture, assert_rejected
) -> None:
    case = write_case(files={"one.txt": "same.txt", "two.txt": "same.txt"})
    write_fixture(case, "one.txt")
    write_fixture(case, "two.txt")

    assert_rejected(
        "summarize-invoice",
        "fixture destinations collide",
        "same.txt",
    )


@pytest.mark.parametrize(
    "file_map",
    [
        pytest.param(
            {"one.txt": "notes", "two.txt": "notes/summary.md"},
            id="file_map={'one.txt': 'notes', 'two.txt': 'notes/summary.md'}",
        ),
        pytest.param(
            {"one.txt": "notes/summary.md", "two.txt": "notes"},
            id="file_map={'one.txt': 'notes/summary.md', 'two.txt': 'notes'}",
        ),
    ],
)
def test_prefix_colliding_fixture_destinations_are_rejected(
    file_map, write_case, write_fixture, assert_rejected
) -> None:
    case = write_case(files=file_map)
    write_fixture(case, "one.txt")
    write_fixture(case, "two.txt")

    assert_rejected(
        "fixture destinations collide",
        "notes",
        "notes/summary.md",
    )


def test_invalid_assertion_json_is_rejected(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(case / "assertion.json", "{ not json")

    assert_rejected("summarize-invoice", "assertion.json", "invalid JSON")


def test_non_utf8_assertion_file_is_rejected(write_case, assert_rejected) -> None:
    case = write_case()
    (case / "assertion.json").write_bytes(b"\xff\xfe")

    assert_rejected("summarize-invoice", "assertion.json", "UTF-8")


def test_assertion_document_must_be_an_object(
    assert_assertions_rejected,
) -> None:
    assert_assertions_rejected(
        ["The output states the total."],
        "summarize-invoice",
        "assertion.json",
        "JSON object",
    )


def test_empty_assertion_document_is_rejected(
    assert_assertions_rejected,
) -> None:
    assert_assertions_rejected(
        {},
        "summarize-invoice",
        "assertion.json",
        "at least one assertion",
    )


def test_duplicate_assertion_key_is_rejected(
    write_case, write_raw, assert_rejected
) -> None:
    case = write_case()
    write_raw(
        case / "assertion.json",
        '{"output-states-total": "One", "output-states-total": "Two"}',
    )

    assert_rejected("summarize-invoice", "duplicate key", "output-states-total")


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("Output states total", id="name=Output states total"),
        pytest.param("Output", id="name=Output"),
        pytest.param("output_states_total", id="name=output_states_total"),
        pytest.param("-output-states-total", id="name=-output-states-total"),
        pytest.param("output-states-total-", id="name=output-states-total-"),
        pytest.param("output--states-total", id="name=output--states-total"),
        pytest.param("output.states.total", id="name=output.states.total"),
    ],
)
def test_non_kebab_case_assertion_names_are_rejected(
    name, assert_assertions_rejected
) -> None:
    assert_assertions_rejected(
        {name: "The output states the total."},
        "assertion name",
        name,
        "kebab-case",
    )


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(42, id="value=42"),
        pytest.param(True, id="value=True"),
        pytest.param(None, id="value=None"),
        pytest.param(["claim"], id="value=['claim']"),
        pytest.param({"claim": "text"}, id="value={'claim': 'text'}"),
    ],
)
def test_non_string_assertion_values_are_rejected(
    value, assert_assertions_rejected
) -> None:
    assert_assertions_rejected(
        {"output-states-total": value},
        "assertion",
        "output-states-total",
        "must be a string",
    )


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("", id="value=''"),
        pytest.param("   ", id="value='   '"),
        pytest.param("\n\t", id="value='\\n\\t'"),
    ],
)
def test_empty_assertion_values_are_rejected(value, assert_assertions_rejected) -> None:
    assert_assertions_rejected(
        {"output-states-total": value},
        "assertion",
        "output-states-total",
        "must not be empty",
    )


def test_symlinked_tests_directory_is_rejected(
    temp_dir, skill_dir, assert_rejected
) -> None:
    real = temp_dir / "real-tests"
    (skill_dir / "tests").rename(real)
    os.symlink(real, skill_dir / "tests")

    assert_rejected("tests", "symlink")


def test_symlinked_case_directory_is_rejected(
    temp_dir, skill_dir, assert_rejected
) -> None:
    outside = temp_dir / "outside-case"
    outside.mkdir()
    (outside / "eval.json").write_text(
        json.dumps({"prompt": "Summarize input.txt.", "files": {}}),
        encoding="utf-8",
    )
    (outside / "assertion.json").write_text(
        json.dumps({"output-mentions-total": "The output states the total."}),
        encoding="utf-8",
    )
    os.symlink(outside, skill_dir / "tests" / "linked-case")

    assert_rejected("linked-case", "symlink")


def test_symlinked_eval_file_is_rejected(temp_dir, write_case, assert_rejected) -> None:
    case = write_case()
    real = temp_dir / "real-eval.json"
    real.write_text(
        json.dumps({"prompt": "Summarize input.txt.", "files": {}}),
        encoding="utf-8",
    )
    (case / "eval.json").unlink()
    os.symlink(real, case / "eval.json")

    assert_rejected("eval.json", "symlink")


def test_symlinked_assertion_file_is_rejected(
    temp_dir, write_case, assert_rejected
) -> None:
    case = write_case()
    real = temp_dir / "real-assertion.json"
    real.write_text(
        json.dumps({"output-mentions-total": "The output states the total."}),
        encoding="utf-8",
    )
    (case / "assertion.json").unlink()
    os.symlink(real, case / "assertion.json")

    assert_rejected("assertion.json", "symlink")


@pytest.mark.parametrize(
    "file_map",
    [
        pytest.param(
            {"input.txt": "bad\u0000destination"},
            id="file_map={'input.txt': 'bad\\x00destination'}",
        ),
        pytest.param(
            {"bad\u0000source": "input.txt"},
            id="file_map={'bad\\x00source': 'input.txt'}",
        ),
    ],
)
def test_nul_byte_fixture_paths_are_rejected(
    file_map, write_case, assert_rejected
) -> None:
    write_case(files=file_map)

    assert_rejected("NUL")
