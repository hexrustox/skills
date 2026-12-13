"""Command-line entry point for description-trigger."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from description_trigger.cases import CaseFileError, CaseSet, load_case_set
from description_trigger.evaluate import evaluate_cases, format_report
from description_trigger.probe import ProbeError, read_opencode_version
from description_trigger.skill import (
    SkillError,
    resolve_skill_directory,
    validate_skill,
)

DEFAULT_TIMEOUT_SECONDS: float | None = None
DEFAULT_REPEATS = 1
DEFAULT_JOBS = 1


def _positive_int(value: str) -> int:
    """Parse a positive whole number."""
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def _timeout_seconds(value: str) -> float:
    """Parse a positive timeout duration in seconds."""
    try:
        seconds = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("timeout must be a number") from error
    if not math.isfinite(seconds):
        raise argparse.ArgumentTypeError("timeout must be finite")
    if seconds <= 0:
        raise argparse.ArgumentTypeError("timeout must be greater than zero")
    return seconds


def main(argv: list[str] | None = None) -> int:
    """Run the command-line interface."""
    parser = argparse.ArgumentParser(
        prog="description-trigger",
        description="Test whether skill descriptions trigger when they should.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate",
        help="Validate one skill and its trigger case file.",
        description="Validate one skill and its trigger case file without running OpenCode.",
    )
    validate.add_argument(
        "skill_dir",
        metavar="skill-dir",
        type=Path,
        help="Skill directory to validate.",
    )
    validate.add_argument(
        "--cases",
        dest="cases_path",
        metavar="PATH",
        type=Path,
        help="Case file to validate instead of the default derived from the skill directory.",
    )
    validate.set_defaults(handler=_run_validate)

    evaluate = subparsers.add_parser(
        "evaluate",
        help="Run one isolated probe per trigger case.",
        description=(
            "Run one isolated OpenCode probe per trigger case without the "
            "authoring eligibility and coverage checks."
        ),
    )
    evaluate.add_argument(
        "skill_dir",
        metavar="skill-dir",
        type=Path,
        help="Skill directory to evaluate.",
    )
    evaluate.add_argument(
        "--cases",
        dest="cases_path",
        metavar="PATH",
        type=Path,
        help="Case file to evaluate instead of the default derived from the skill directory.",
    )
    evaluate.add_argument(
        "--model",
        required=True,
        metavar="MODEL",
        help="Model for the OpenCode run under test, as provider/model[#variant].",
    )
    evaluate.add_argument(
        "--repeats",
        type=_positive_int,
        default=DEFAULT_REPEATS,
        metavar="N",
        help="Run each case N times (default: %(default)s).",
    )
    concurrency = evaluate.add_mutually_exclusive_group()
    concurrency.add_argument(
        "--jobs",
        type=_positive_int,
        default=DEFAULT_JOBS,
        metavar="N",
        help=(
            "Run up to N probes in parallel (default: %(default)s); "
            "cannot be combined with --parallel."
        ),
    )
    concurrency.add_argument(
        "--parallel",
        action="store_true",
        help=(
            "Run every case and repeat at once by setting jobs to "
            "cases * repeats; cannot be combined with --jobs."
        ),
    )
    evaluate.add_argument(
        "--timeout",
        type=_timeout_seconds,
        default=DEFAULT_TIMEOUT_SECONDS,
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


def _validate_preflight(arguments: argparse.Namespace) -> CaseSet | None:
    try:
        validate_skill(arguments.skill_dir)
        return load_case_set(arguments.skill_dir, arguments.cases_path)
    except (CaseFileError, SkillError) as error:
        print(f"error: {error}", file=sys.stderr)
        return None


def _evaluate_preflight(arguments: argparse.Namespace) -> CaseSet | None:
    try:
        skill = resolve_skill_directory(arguments.skill_dir)
        return load_case_set(skill, arguments.cases_path, require_coverage=False)
    except (CaseFileError, SkillError) as error:
        print(f"error: {error}", file=sys.stderr)
        return None


def _run_validate(arguments: argparse.Namespace) -> int:
    case_set = _validate_preflight(arguments)
    if case_set is None:
        return 2

    print(f"Skill: {case_set.skill_id}")
    print(f"Case file: {case_set.path}")
    print(f"Positive: {case_set.positive_count}")
    print(f"Negative: {case_set.negative_count}")
    return 0


def _run_evaluate(arguments: argparse.Namespace) -> int:
    case_set = _evaluate_preflight(arguments)
    if case_set is None:
        return 2

    try:
        opencode_version = read_opencode_version()
    except ProbeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    jobs = (
        len(case_set.cases) * arguments.repeats
        if arguments.parallel
        else arguments.jobs
    )

    try:
        report = evaluate_cases(
            arguments.skill_dir,
            case_set,
            arguments.model,
            opencode_version,
            arguments.timeout,
            repeats=arguments.repeats,
            jobs=jobs,
            keep=arguments.keep,
            standalone=arguments.standalone,
        )
    except ProbeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(format_report(report))
    return report.exit_code
