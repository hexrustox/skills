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
from skill_report import (
    CommonSummary,
    Report,
    ReportSection,
    RunRootState,
    SummaryField,
)
from skill_report import format_report as format_shared_report

from output_eval.errors import EvaluationError, translate_adapter_error
from output_eval.feedback import FeedbackReport, run_feedback
from output_eval.grader import (
    GradeError,
    prepare_grader,
    read_grade,
    run_grader,
)
from output_eval.layout import Artifact, RunLayout, case_directory_name
from output_eval.suite import EvalCase, EvalSuite
from output_eval.target import combined_prompt, prepare_case, run_target
from output_eval.transcript import LoadResult, interpret_transcript

RUN_ROOT = Path("/tmp") / "output-eval"
RUN_ROOT_ENV = "SKILL_EVALUATION_RUN_ROOT"
RUN_PREFIX = "run-"
DEFAULT_TIMEOUT: float | None = None


class ResultState(StrEnum):
    """The user-visible outcome of one case or run."""

    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"


class LoadState(StrEnum):
    """The user-visible outcome of one run's skill-load check."""

    LOADED = "LOADED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class AssertionResult:
    """One assertion's graded value, or None when it was not graded."""

    name: str
    value: bool | None


@dataclass(frozen=True)
class RepeatResult:
    """One independent case repeat's state, load, assertions, and detail."""

    state: ResultState
    load: LoadState
    duration: float
    assertions: tuple[AssertionResult, ...]
    note: str | None = None
    error: str | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class CaseResult:
    """One case's ordered repeat results with aggregated case-level values."""

    case_id: str
    runs: tuple[RepeatResult, ...]

    def __post_init__(self) -> None:
        if not self.runs:
            raise ValueError("case result requires at least one repeat")

    @property
    def state(self) -> ResultState:
        """Return ERROR if any run errored, PASS if all passed, else FAIL."""
        if any(run.state is ResultState.ERROR for run in self.runs):
            return ResultState.ERROR
        if all(run.state is ResultState.PASS for run in self.runs):
            return ResultState.PASS
        return ResultState.FAIL

    @property
    def load(self) -> LoadState:
        """Return LOADED only when every run loaded the skill."""
        if all(run.load is LoadState.LOADED for run in self.runs):
            return LoadState.LOADED
        return LoadState.ERROR

    @property
    def duration(self) -> float:
        """Return the summed duration of every run."""
        return sum((run.duration for run in self.runs), 0.0)

    @property
    def matched(self) -> int:
        """Return the number of repeats whose state passed."""
        return sum(run.state is ResultState.PASS for run in self.runs)


@dataclass(frozen=True)
class EvaluationReport:
    """The complete outcome of one evaluation invocation."""

    skill_id: str
    case_path: Path
    run_root: Path
    model: str
    grader_model: str
    feedback_model: str
    opencode_version: str
    duration: float
    results: tuple[CaseResult, ...]
    feedback: FeedbackReport
    run_root_state: RunRootState
    warnings: tuple[str, ...] = ()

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
    def total_runs(self) -> int:
        return sum(len(result.runs) for result in self.results)

    @property
    def exit_code(self) -> int:
        if self.errored:
            return 2
        if self.failed:
            return 1
        return 0


def read_opencode_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        return opencode_adapter.read_version()
    except opencode_adapter.OpenCodeError as error:
        raise translate_adapter_error(error) from error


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
    repeats: int = 1,
    jobs: int = 1,
    standalone: bool = False,
    keep: bool = False,
) -> EvaluationReport:
    """Run every case, grade it, then synthesize one run-level feedback file."""
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    tasks = [(case, repeat) for case in suite.cases for repeat in range(1, repeats + 1)]
    _validate_repeat_directories(tasks)
    started = time.monotonic()
    resolved_grader_model = grader_model if grader_model is not None else model
    resolved_feedback_model = (
        feedback_model if feedback_model is not None else resolved_grader_model
    )
    opencode_version = read_opencode_version()
    layout = RunLayout(create_run_root(), suite.skill_id)
    results = _run_cases(
        suite,
        layout,
        model,
        resolved_grader_model,
        timeout,
        repeats,
        jobs,
        standalone,
    )
    feedback = run_feedback(
        suite,
        layout,
        feedback_model=resolved_feedback_model,
        case_summaries=_feedback_summaries(results),
        timeout=timeout,
        standalone=standalone,
    )
    clean = all(result.state is ResultState.PASS for result in results) and not (
        feedback.failed
    )
    warnings: list[str] = []
    if feedback.failed:
        warnings.append("feedback failed; keeping the run root.")
    run_root_state = RunRootState.KEPT
    if not keep and clean:
        cleanup_error = _cleanup_run_root(layout.run_root)
        if cleanup_error is None:
            run_root_state = RunRootState.DELETED
        else:
            warnings.append(cleanup_error)
    return EvaluationReport(
        skill_id=suite.skill_id,
        case_path=suite.cases_dir,
        run_root=layout.run_root,
        model=model,
        grader_model=resolved_grader_model,
        feedback_model=resolved_feedback_model,
        opencode_version=opencode_version,
        duration=time.monotonic() - started,
        results=results,
        feedback=feedback,
        run_root_state=run_root_state,
        warnings=tuple(warnings),
    )


def _validate_repeat_directories(
    tasks: list[tuple[EvalCase, int]],
) -> None:
    """Reject directory name collisions before creating the run root."""
    names = [case_directory_name(case.identifier, repeat) for case, repeat in tasks]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        joined = ", ".join(duplicates)
        raise EvaluationError(
            f"case directory names collide: {joined}; "
            "rename case IDs so no ID is another ID plus a repeat suffix"
        )


def _cleanup_run_root(run_root: Path) -> str | None:
    """Delete the run root and return an error when deletion fails."""
    try:
        shutil.rmtree(run_root)
    except FileNotFoundError:
        return None
    except OSError as error:
        return f"could not delete the run root {run_root}: {error}"
    return None


def _run_cases(
    suite: EvalSuite,
    layout: RunLayout,
    model: str,
    grader_model: str,
    timeout: float | None,
    repeats: int,
    jobs: int,
    standalone: bool,
) -> tuple[CaseResult, ...]:
    tasks = [(case, repeat) for case in suite.cases for repeat in range(1, repeats + 1)]

    def run_one(task: tuple[EvalCase, int]) -> RepeatResult:
        case, repeat = task
        return _evaluate_repeat(
            suite,
            case,
            repeat,
            layout,
            model,
            grader_model,
            timeout,
            standalone,
        )

    if jobs == 1:
        # Keep the default path in-process so one job has no pool overhead.
        runs = [run_one(task) for task in tasks]
    else:
        with ThreadPoolExecutor(
            max_workers=jobs, thread_name_prefix="output-eval"
        ) as executor:
            # map keeps results in task order rather than completion order.
            runs = list(executor.map(run_one, tasks))

    runs_by_case: dict[str, list[RepeatResult]] = {
        case.identifier: [] for case in suite.cases
    }
    for (case, _), run in zip(tasks, runs, strict=True):
        runs_by_case[case.identifier].append(run)
    return tuple(
        CaseResult(
            case_id=case.identifier,
            runs=tuple(runs_by_case[case.identifier]),
        )
        for case in suite.cases
    )


def _evaluate_repeat(
    suite: EvalSuite,
    case: EvalCase,
    repeat: int,
    layout: RunLayout,
    model: str,
    grader_model: str,
    timeout: float | None,
    standalone: bool,
) -> RepeatResult:
    started = time.monotonic()
    case_layout = layout.case(case.identifier, repeat)
    try:
        target_role = prepare_case(suite, case, case_layout)
    except EvaluationError as error:
        return _error_result(case, started, str(error))

    workspace_before = case_layout.workspace_digests()
    try:
        run = run_target(
            target_role,
            model,
            combined_prompt(suite.skill_id, case.prompt),
            timeout=timeout,
            standalone=standalone,
        )
        run_outcome = opencode_adapter.interpret_run(run, suite.skill_id)
        output = run_outcome.final_output
        case_layout.write(Artifact.TARGET_TRANSCRIPT, run.stdout)
        case_layout.write(Artifact.TARGET_STDERR, run.stderr)
        case_layout.write(Artifact.OUTPUT, output)
    except (EvaluationError, OSError) as error:
        return _error_result(case, started, str(error))

    load = interpret_transcript(run_outcome, suite.skill_id)
    if load.error is not None:
        return _error_result(case, started, load.error, load)

    workspace_changed = case_layout.workspace_digests() != workspace_before
    if run_outcome.returncode != 0 and not output.strip() and not workspace_changed:
        return _error_result(
            case,
            started,
            f"target exited with {run_outcome.returncode} after loading "
            f"{suite.skill_id} with no output and no workspace changes",
            load,
        )

    try:
        grader_role = prepare_grader(case, case_layout)
    except EvaluationError as error:
        return _error_result(case, started, str(error), load)

    try:
        grader_run = run_grader(
            grader_role,
            grader_model,
            timeout=timeout,
            standalone=standalone,
        )
        case_layout.write(Artifact.GRADER_TRANSCRIPT, grader_run.stdout)
        case_layout.write(Artifact.GRADER_STDERR, grader_run.stderr)
    except (EvaluationError, OSError) as error:
        return _error_result(case, started, str(error), load)

    if grader_run.timeout is not None:
        return _error_result(
            case,
            started,
            opencode_adapter.format_timeout(grader_run.timeout, "grader"),
            load,
        )

    try:
        values = read_grade(case_layout, case.assertions)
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
    return RepeatResult(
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
        total = len(result.runs)
        for index, run in enumerate(result.runs, start=1):
            line = (
                f"{result.case_id}: {run.state} load={run.load} (run {index}/{total})"
            )
            if run.error:
                line += f"; Error: {_single_line(run.error)}"
            if run.note:
                line += f"; Note: {_single_line(run.note)}"
            for diagnostic in run.diagnostics:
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
) -> RepeatResult:
    loaded = load is not None and load.loaded
    return RepeatResult(
        state=ResultState.ERROR,
        load=LoadState.LOADED if loaded else LoadState.ERROR,
        duration=time.monotonic() - started,
        assertions=_ungraded(case),
        note=load.note if load is not None else None,
        error=error,
        diagnostics=load.diagnostics if load is not None else (),
    )


def format_report(report: EvaluationReport) -> str:
    """Render the tool-local evaluation report through the shared seam."""
    return format_shared_report(_shared_report(report))


def _shared_report(report: EvaluationReport) -> Report:
    sections = tuple(
        ReportSection(heading=None, lines=_case_lines(result))
        for result in report.results
    )
    sections = (
        *sections,
        ReportSection(heading="Feedback", lines=_feedback_lines(report.feedback)),
    )
    summary = CommonSummary(
        passed=report.passed,
        failed=report.failed,
        errored=report.errored,
        cases=len(report.results),
        runs=report.total_runs,
        skill_id=report.skill_id,
        case_path=report.case_path,
        model=report.model,
        opencode_version=report.opencode_version,
        total_duration=report.duration,
        run_root=report.run_root,
        run_root_state=report.run_root_state,
    )
    fields = tuple(
        SummaryField(label=label, value=value)
        for label, value in (
            ("Grader model", report.grader_model),
            ("Feedback model", report.feedback_model),
        )
        if value != report.model
    )
    return Report(
        sections=sections,
        summary=summary,
        fields=fields,
        warnings=report.warnings,
    )


def _case_lines(result: CaseResult) -> tuple[str, ...]:
    multiple = len(result.runs) > 1
    matched = f" matched={result.matched}/{len(result.runs)}" if multiple else ""
    lines = [
        (
            f"{result.state} {result.case_id} load={result.load}{matched} "
            f"duration={result.duration:.2f}s"
        )
    ]
    for index, run in enumerate(result.runs, start=1):
        if multiple:
            lines.append(
                f"  Run {index}: {run.state} load={run.load} "
                f"duration={run.duration:.2f}s"
            )
            prefix = "    "
        else:
            prefix = "  "
        if run.note:
            lines.append(f"{prefix}Note: {run.note}")
        if run.error:
            lines.append(f"{prefix}Error: {run.error}")
        for diagnostic in run.diagnostics:
            lines.append(f"{prefix}Diagnostic: {diagnostic}")
        for assertion in run.assertions:
            lines.append(
                f"{prefix}Assertion {assertion.name}: {_format_value(assertion.value)}"
            )
    return tuple(lines)


def _feedback_lines(feedback: FeedbackReport) -> tuple[str, ...]:
    lines: list[str] = []
    if feedback.content is None:
        lines.append("  (no feedback.md was written)")
    else:
        lines.extend(feedback.content.rstrip("\n").splitlines())
    if feedback.failed:
        lines.extend(["", f"Feedback error: {feedback.error}"])
        if feedback.stderr:
            lines.append("Feedback stderr:")
            lines.extend(feedback.stderr.rstrip("\n").splitlines())
    return tuple(lines)


def _format_value(value: bool | None) -> str:
    if value is None:
        return "ERROR"
    return "true" if value else "false"
