"""Command-line entry point for skill-evaluation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from skill_evaluation.suite import SuiteError, load_suite


def main(argv: list[str] | None = None) -> int:
    """Run the command-line interface."""
    parser = argparse.ArgumentParser(
        prog="skill-evaluation",
        description="Author and run skill output evaluations.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate",
        help="Validate one skill's eval cases.",
        description="Validate one skill's eval cases without launching OpenCode.",
    )
    validate.add_argument(
        "skill_dir",
        metavar="skill-dir",
        type=Path,
        help="Skill directory to validate.",
    )
    validate.set_defaults(handler=_run_validate)

    arguments = parser.parse_args(argv)
    return arguments.handler(arguments)


def _run_validate(arguments: argparse.Namespace) -> int:
    try:
        suite = load_suite(arguments.skill_dir)
    except SuiteError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(f"Skill: {suite.skill_id}")
    print(f"Cases: {suite.case_count}")
    print(f"Assertions: {suite.assertion_count}")
    print(f"Fixtures: {suite.fixture_count}")
    return 0
