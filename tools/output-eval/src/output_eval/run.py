"""Run one skill's evaluation cases, grade assertions, and report results."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import opencode_adapter

from output_eval.feedback import FeedbackReport, run_feedback
from output_eval.grader import (
    GRADE_NAME,
    GRADER_STDERR_NAME,
    GRADER_TRANSCRIPT_NAME,
    GradeError,
    prepare_grader,
    read_grade,
    run_grader,
)
from output_eval.suite import EvalCase, EvalSuite
from output_eval.target import (
    OUTPUT_NAME,
    STDERR_NAME,
    TRANSCRIPT_NAME,
    WORKSPACE,
    EvaluationError,
    combined_prompt,
    format_seconds,
    prepare_case,
    read_opencode_version,
    run_agent,
    workspace_file_digests,
)
from output_eval.transcript import LoadResult, interpret_transcript

RUN_ROOT = Path("/tmp") / "output-eval"
RUN_ROOT_ENV = "SKILL_EVALUATION_RUN_ROOT"
RUN_PREFIX = "run-"
DEFAULT_TIMEOUT: float | None = None


class ResultState(StrEnum):
    """The user-visible outcome of one case."""

    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"


class LoadState(StrEnum):
    """The user-visible outcome of one case's skill-load check."""

    LOADED = "LOADED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class AssertionResult:
    """One assertion's graded value, or None when it was not graded."""

    name: str
    value: bool | None


@dataclass(frozen=True)
class CaseResult:
    """One case's state, load status, and assertion results."""

    case_id: str
    state: ResultState
    load: LoadState
    duration: float
    assertions: tuple[AssertionResult, ...]
    note: str | None = None
    error: str | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvaluationReport:
    """The complete outcome of one evaluation invocation."""

    skill_id: str
    run_root: Path
    model: str
    grader_model: str
    feedback_model: str
    opencode_version: str
    duration: float
    results: tuple[CaseResult, ...]
    feedback: FeedbackReport
    run_root_kept: bool

    @property
    def passed(self) -> int:
        return sum(result.state is ResultState.PASS for result in self.results)

    @property
    def failed(self) -> int:
        return sum(result.state is ResultState.FAIL for result in self.results)

    @property
    def errored(self) -> int:
        return sum(result.state is ResultState.ERROR for result in self.results)

    @property
    def exit_code(self) -> int:
        if self.errored:
            return 2
        if self.failed:
            return 1
        return 0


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
    grader_model: str | None = None,
    feedback_model: str | None = None,
    timeout: float | None = DEFAULT_TIMEOUT,
    jobs: int = 1,
    standalone: bool = False,
    keep: bool = False,
) -> EvaluationReport:
    """Run every case, grade it, then synthesize one run-level feedback file."""
    started = time.monotonic()
    resolved_grader_model = grader_model if grader_model is not None else model
    resolved_feedback_model = (
        feedback_model if feedback_model is not None else resolved_grader_model
    )
    opencode_version = read_opencode_version()
    run_root = create_run_root()
    results = _run_cases(
        suite,
        run_root,
        model,
        resolved_grader_model,
        timeout,
        jobs,
        standalone,
    )
    feedback = run_feedback(
        suite,
        run_root,
        target_model=model,
        grader_model=resolved_grader_model,
        feedback_model=resolved_feedback_model,
        case_summaries=_feedback_summaries(results),
        timeout=timeout,
        standalone=standalone,
    )
    clean = all(result.state is ResultState.PASS for result in results) and not (
        feedback.failed
    )
    return EvaluationReport(
        skill_id=suite.skill_id,
        run_root=run_root,
        model=model,
        grader_model=resolved_grader_model,
        feedback_model=resolved_feedback_model,
        opencode_version=opencode_version,
        duration=time.monotonic() - started,
        results=results,
        feedback=feedback,
        run_root_kept=keep or not clean,
    )


def cleanup_run_root(report: EvaluationReport) -> str | None:
    """Delete the run root when the report marks it disposable.

    The caller must print the report before calling this so the feedback and
    the disposition survive the deletion. Returns an error when deletion fails.
    """
    if report.run_root_kept:
        return None
    try:
        shutil.rmtree(report.run_root)
    except OSError as error:
        return f"could not delete the run root {report.run_root}: {error}"
    return None


def _run_cases(
    suite: EvalSuite,
    run_root: Path,
    model: str,
    grader_model: str,
    timeout: float | None,
    jobs: int,
    standalone: bool,
) -> tuple[CaseResult, ...]:
    def run_one(case: EvalCase) -> CaseResult:
        return _evaluate_case(
            suite,
            case,
            run_root,
            model,
            grader_model,
            timeout,
            standalone,
        )

    if jobs == 1:
        # Keep the default path in-process so one job has no pool overhead.
        return tuple(run_one(case) for case in suite.cases)
    with ThreadPoolExecutor(
        max_workers=jobs, thread_name_prefix="output-eval"
    ) as executor:
        # map keeps the report in suite order rather than completion order.
        return tuple(executor.map(run_one, suite.cases))


def _evaluate_case(
    suite: EvalSuite,
    case: EvalCase,
    run_root: Path,
    model: str,
    grader_model: str,
    timeout: float | None,
    standalone: bool,
) -> CaseResult:
    started = time.monotonic()
    directory = run_root / case.identifier
    try:
        agent_name = prepare_case(suite, case, directory)
    except (EvaluationError, OSError) as error:
        return _error_result(case, started, str(error))

    workspace = directory / WORKSPACE
    workspace_before = workspace_file_digests(workspace)
    try:
        run = run_agent(
            workspace,
            agent_name,
            model,
            combined_prompt(suite.skill_id, case.prompt),
            timeout=timeout,
            standalone=standalone,
        )
        facts = opencode_adapter.read_transcript(run.stdout, suite.skill_id)
        output = facts.final_output
        (directory / TRANSCRIPT_NAME).write_text(run.stdout, encoding="utf-8")
        (directory / STDERR_NAME).write_text(run.stderr, encoding="utf-8")
        (directory / OUTPUT_NAME).write_text(output, encoding="utf-8")
    except (EvaluationError, OSError) as error:
        return _error_result(case, started, str(error))

    if run.timed_out:
        # A run can only time out when a limit was configured.
        assert timeout is not None
        load = interpret_transcript(facts, 0, suite.skill_id)
        return _error_result(
            case,
            started,
            f"target timed out after {format_seconds(timeout)}",
            load,
        )

    load = interpret_transcript(facts, run.returncode, suite.skill_id)
    if not load.loaded:
        return _error_result(
            case, started, load.error or "target skill was not loaded", load
        )

    workspace_changed = workspace_file_digests(workspace) != workspace_before
    if run.returncode != 0 and not output.strip() and not workspace_changed:
        return _error_result(
            case,
            started,
            f"target exited with {run.returncode} after loading {suite.skill_id} "
            "with no output and no workspace changes",
            load,
        )

    try:
        grader_agent = prepare_grader(case, directory, run_root)
    except (EvaluationError, OSError) as error:
        return _error_result(case, started, str(error), load)

    try:
        grader_run = run_grader(
            directory,
            grader_agent,
            grader_model,
            timeout=timeout,
            standalone=standalone,
        )
        (directory / GRADER_TRANSCRIPT_NAME).write_text(
            grader_run.stdout, encoding="utf-8"
        )
        (directory / GRADER_STDERR_NAME).write_text(grader_run.stderr, encoding="utf-8")
    except (EvaluationError, OSError) as error:
        return _error_result(case, started, str(error), load)

    if grader_run.timed_out:
        # A run can only time out when a limit was configured.
        assert timeout is not None
        return _error_result(
            case,
            started,
            f"grader timed out after {format_seconds(timeout)}",
            load,
        )

    try:
        values = read_grade(directory / GRADE_NAME, case.assertions)
    except GradeError as error:
        return _error_result(case, started, str(error), load)

    assertions = tuple(
        AssertionResult(name=assertion.name, value=values[assertion.name])
        for assertion in case.assertions
    )
    state = (
        ResultState.PASS
        if all(assertion.value for assertion in assertions)
        else ResultState.FAIL
    )
    return CaseResult(
        case_id=case.identifier,
        state=state,
        load=LoadState.LOADED,
        duration=time.monotonic() - started,
        assertions=assertions,
        note=load.note,
        diagnostics=load.diagnostics,
    )


def _feedback_summaries(results: tuple[CaseResult, ...]) -> tuple[str, ...]:
    summaries: list[str] = []
    for result in results:
        line = f"{result.case_id}: {result.state} load={result.load}"
        if result.error:
            line += f"; Error: {_single_line(result.error)}"
        if result.note:
            line += f"; Note: {_single_line(result.note)}"
        for diagnostic in result.diagnostics:
            line += f"; Diagnostic: {_single_line(diagnostic)}"
        summaries.append(line)
    return tuple(summaries)


def _single_line(value: str) -> str:
    return " ".join(value.split())


def _ungraded(case: EvalCase) -> tuple[AssertionResult, ...]:
    return tuple(
        AssertionResult(name=assertion.name, value=None)
        for assertion in case.assertions
    )


def _error_result(
    case: EvalCase,
    started: float,
    error: str,
    load: LoadResult | None = None,
) -> CaseResult:
    loaded = load is not None and load.loaded
    return CaseResult(
        case_id=case.identifier,
        state=ResultState.ERROR,
        load=LoadState.LOADED if loaded else LoadState.ERROR,
        duration=time.monotonic() - started,
        assertions=_ungraded(case),
        note=load.note if load is not None else None,
        error=error,
        diagnostics=load.diagnostics if load is not None else (),
    )


def format_report(report: EvaluationReport) -> str:
    """Render the per-case results, feedback, and run metadata.

    The run-root disposition is left to ``format_run_root`` so the CLI can
    report the outcome after attempting cleanup.
    """
    lines: list[str] = []
    for result in report.results:
        lines.append(
            f"{result.state} {result.case_id} load={result.load} "
            f"duration={result.duration:.2f}s"
        )
        if result.note:
            lines.append(f"  Note: {result.note}")
        if result.error:
            lines.append(f"  Error: {result.error}")
        for diagnostic in result.diagnostics:
            lines.append(f"  Diagnostic: {diagnostic}")
        for assertion in result.assertions:
            lines.append(
                f"  Assertion {assertion.name}: {_format_value(assertion.value)}"
            )

    lines.extend(_format_feedback(report.feedback))
    lines.extend(
        [
            "",
            "Summary:",
            f"  Passed: {report.passed}",
            f"  Failed: {report.failed}",
            f"  Error: {report.errored}",
            f"  Cases: {len(report.results)}",
            f"  Skill: {report.skill_id}",
            f"  Model: {report.model}",
            f"  Grader model: {report.grader_model}",
            f"  Feedback model: {report.feedback_model}",
            f"  OpenCode version: {report.opencode_version}",
            f"  Total duration: {report.duration:.2f}s",
        ]
    )
    return "\n".join(lines)


def format_run_root(report: EvaluationReport, *, deleted: bool) -> str:
    """Render the run-root path and its actual disposition after cleanup."""
    disposition = "deleted" if deleted else "kept"
    return f"  Run root: {report.run_root} ({disposition})"


def _format_feedback(feedback: FeedbackReport) -> list[str]:
    lines = ["", "Feedback:"]
    if feedback.content is None:
        lines.append("  (no feedback.md was written)")
    else:
        lines.extend(feedback.content.rstrip("\n").splitlines())
    if feedback.failed:
        lines.extend(["", f"Feedback error: {feedback.error}"])
        if feedback.stderr:
            lines.append("Feedback stderr:")
            lines.extend(feedback.stderr.rstrip("\n").splitlines())
        lines.extend(["", "Warning: feedback failed; keeping the run root."])
    return lines


def _format_value(value: bool | None) -> str:
    if value is None:
        return "ERROR"
    return "true" if value else "false"
