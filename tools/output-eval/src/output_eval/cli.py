"""Command-line entry point for output-eval."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from skill_repeats import RepeatPlanError, parse_positive_count

from output_eval.run import (
    DEFAULT_TIMEOUT,
    EvaluationError,
    evaluate_cases,
    format_report,
)
from output_eval.suite import SuiteError, load_suite


def main(argv: list[str] | None = None) -> int:
    """Run the command-line interface."""
    parser = argparse.ArgumentParser(
        prog="output-eval",
        description="Validate and evaluate output-eval cases.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate",
        help="Validate one skill's output-eval cases.",
        description="Validate one skill's output-eval cases without launching OpenCode.",
    )
    validate.add_argument(
        "skill_dir",
        metavar="skill-dir",
        type=Path,
        help="Skill directory to validate.",
    )
    _add_cases_argument(validate, "Case directory to validate")
    validate.set_defaults(handler=_run_validate)

    evaluate = subparsers.add_parser(
        "evaluate",
        help="Run one skill's output-eval cases against an isolated target role.",
        description="Run one skill's output-eval cases against an isolated target role.",
    )
    evaluate.add_argument(
        "skill_dir",
        metavar="skill-dir",
        type=Path,
        help="Skill directory to evaluate.",
    )
    _add_cases_argument(evaluate, "Case directory to evaluate")
    evaluate.add_argument(
        "--model",
        required=True,
        metavar="MODEL",
        help="Model for the OpenCode run under test, as provider/model[#variant].",
    )
    evaluate.add_argument(
        "--grader-model",
        metavar="MODEL",
        help="Model for the grader role; defaults to --model.",
    )
    evaluate.add_argument(
        "--feedback-model",
        metavar="MODEL",
        help="Model for the run-level feedback role; defaults to the grader model.",
    )
    evaluate.add_argument(
        "--repeats",
        type=_positive_count,
        default=1,
        metavar="N",
        help="Run each case N times (default: %(default)s).",
    )
    concurrency = evaluate.add_mutually_exclusive_group()
    concurrency.add_argument(
        "--jobs",
        type=_positive_count,
        default=1,
        metavar="N",
        help=(
            "Maximum cases to run concurrently (default: %(default)s), "
            "counting each repeat separately; cannot be combined with --parallel."
        ),
    )
    concurrency.add_argument(
        "--parallel",
        action="store_true",
        help=(
            "Run every case and repeat at once by setting jobs to cases * repeats; "
            "cannot be combined with --jobs."
        ),
    )
    evaluate.add_argument(
        "--timeout",
        type=_positive_seconds,
        default=DEFAULT_TIMEOUT,
        metavar="SECONDS",
        help="Timeout for each OpenCode run in seconds (default: %(default)s).",
    )
    evaluate.add_argument(
        "--standalone",
        action="store_true",
        help="Pass --standalone to opencode run to avoid a shared background service.",
    )
    evaluate.add_argument(
        "--keep",
        action="store_true",
        help="Keep run directories even when every case passes.",
    )
    evaluate.set_defaults(handler=_run_evaluate)

    arguments = parser.parse_args(argv)
    return arguments.handler(arguments)


def _add_cases_argument(parser: argparse.ArgumentParser, action: str) -> None:
    parser.add_argument(
        "--cases",
        dest="cases_dir",
        metavar="PATH",
        type=Path,
        help=f"{action} instead of the default derived from the skill directory.",
    )


def _run_validate(arguments: argparse.Namespace) -> int:
    try:
        suite = load_suite(arguments.skill_dir, arguments.cases_dir)
    except SuiteError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(f"Skill: {suite.skill_id}")
    print(f"Cases: {suite.case_count}")
    print(f"Assertions: {suite.assertion_count}")
    print(f"Fixtures: {suite.fixture_count}")
    return 0


def _run_evaluate(arguments: argparse.Namespace) -> int:
    try:
        suite = load_suite(
            arguments.skill_dir,
            arguments.cases_dir,
            require_spec=False,
        )
    except SuiteError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    try:
        report = evaluate_cases(
            suite,
            arguments.model,
            grader_model=arguments.grader_model,
            feedback_model=arguments.feedback_model,
            timeout=arguments.timeout,
            repeats=arguments.repeats,
            jobs=arguments.jobs,
            parallel=arguments.parallel,
            standalone=arguments.standalone,
            keep=arguments.keep,
        )
    except EvaluationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(format_report(report))
    return report.exit_code


def _positive_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a number of seconds"
        ) from error
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("must be a positive number of seconds")
    return seconds


def _positive_count(value: str) -> int:
    try:
        return parse_positive_count(value)
    except RepeatPlanError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
