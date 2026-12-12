"""Run one skill's evaluation cases and report skill loading."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from skill_evaluation.suite import EvalCase, EvalSuite
from skill_evaluation.target import (
    OUTPUT_NAME,
    STDERR_NAME,
    TRANSCRIPT_NAME,
    WORKSPACE,
    EvaluationError,
    combined_prompt,
    prepare_case,
    run_target,
)
from skill_evaluation.transcript import extract_final_output, interpret_transcript

RUN_ROOT = Path("/tmp") / "skill-evaluation"
RUN_ROOT_ENV = "SKILL_EVALUATION_RUN_ROOT"
RUN_PREFIX = "run-"


class LoadState(StrEnum):
    """The user-visible outcome of one case's skill-load check."""

    LOADED = "LOADED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class CaseResult:
    """One case's load status."""

    case_id: str
    state: LoadState
    note: str | None = None
    error: str | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvaluationReport:
    """The complete outcome of one evaluation invocation."""

    run_root: Path
    results: tuple[CaseResult, ...]

    @property
    def exit_code(self) -> int:
        errored = any(result.state is LoadState.ERROR for result in self.results)
        return 2 if errored else 0


def create_run_root() -> Path:
    """Create the shared directory for one evaluation invocation."""
    root = Path(os.environ.get(RUN_ROOT_ENV, str(RUN_ROOT)))
    try:
        root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=root))
    except OSError as error:
        raise EvaluationError(
            f"could not create a run directory in {root}: {error}"
        ) from error


def evaluate_cases(
    suite: EvalSuite,
    model: str,
    *,
    standalone: bool = False,
) -> EvaluationReport:
    """Run every case in a fresh workspace and collect the load results."""
    run_root = create_run_root()
    results = tuple(
        _evaluate_case(suite, case, run_root, model, standalone) for case in suite.cases
    )
    return EvaluationReport(run_root=run_root, results=results)


def _evaluate_case(
    suite: EvalSuite,
    case: EvalCase,
    run_root: Path,
    model: str,
    standalone: bool,
) -> CaseResult:
    directory = run_root / case.identifier
    try:
        agent_name = prepare_case(suite, case, directory)
    except (EvaluationError, OSError) as error:
        return _error_result(case, str(error))

    workspace = directory / WORKSPACE
    try:
        run = run_target(
            workspace,
            agent_name,
            model,
            combined_prompt(suite.skill_id, case.prompt),
            standalone=standalone,
        )
        (directory / TRANSCRIPT_NAME).write_text(run.stdout, encoding="utf-8")
        (directory / STDERR_NAME).write_text(run.stderr, encoding="utf-8")
        (directory / OUTPUT_NAME).write_text(
            extract_final_output(run.stdout), encoding="utf-8"
        )
    except (EvaluationError, OSError) as error:
        return _error_result(case, str(error))

    load = interpret_transcript(run.stdout, run.returncode, suite.skill_id)
    return CaseResult(
        case_id=case.identifier,
        state=LoadState.LOADED if load.loaded else LoadState.ERROR,
        note=load.note,
        error=load.error,
        diagnostics=load.diagnostics,
    )


def _error_result(case: EvalCase, error: str) -> CaseResult:
    return CaseResult(
        case_id=case.identifier,
        state=LoadState.ERROR,
        error=error,
    )


def format_report(report: EvaluationReport) -> str:
    """Render the per-case load status and run root."""
    lines: list[str] = []
    for result in report.results:
        lines.append(f"{result.state} {result.case_id}")
        if result.note:
            lines.append(f"  Note: {result.note}")
        if result.error:
            lines.append(f"  Error: {result.error}")
        for diagnostic in result.diagnostics:
            lines.append(f"  Diagnostic: {diagnostic}")
    lines.extend(["", f"Run root: {report.run_root}"])
    return "\n".join(lines)
