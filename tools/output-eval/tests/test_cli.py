"""Smoke tests for the installed console script."""

from __future__ import annotations


def test_help_runs_from_outside_the_project(
    output_eval_script, run_installed_cli
) -> None:
    assert output_eval_script.is_file(), "missing console script"

    result = run_installed_cli("--help")

    assert result.returncode == 0, result.stderr
    assert "usage: output-eval" in result.stdout
    assert "validate" in result.stdout


def test_validate_help_documents_the_skill_directory(run_installed_cli) -> None:
    result = run_installed_cli("validate", "--help")

    assert result.returncode == 0, result.stderr
    assert "usage: output-eval validate" in result.stdout
    assert "skill-dir" in result.stdout
    assert "--cases" in result.stdout


def test_missing_subcommand_is_rejected(run_installed_cli) -> None:
    result = run_installed_cli()

    assert result.returncode == 2, result.stdout
    assert "usage: output-eval" in result.stderr


def test_missing_skill_directory_argument_is_rejected(run_installed_cli) -> None:
    result = run_installed_cli("validate")

    assert result.returncode == 2, result.stdout
    assert "skill-dir" in result.stderr


def test_extra_argument_is_rejected(run_installed_cli) -> None:
    result = run_installed_cli("validate", "one", "two")

    assert result.returncode == 2, result.stdout
    assert "unrecognized arguments" in result.stderr


def test_unknown_subcommand_is_rejected(run_installed_cli) -> None:
    result = run_installed_cli("frobnicate", "skill")

    assert result.returncode == 2, result.stdout
    assert "invalid choice" in result.stderr
