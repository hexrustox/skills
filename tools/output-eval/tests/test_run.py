"""Tests for the output-eval result model."""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest
from output_eval.run import (
    AssertionResult,
    CaseResult,
    LoadState,
    RepeatResult,
    ResultState,
    create_run_root,
)


def test_create_run_root_uses_the_native_tempdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SKILL_EVALUATION_RUN_ROOT", raising=False)

    with mock.patch("output_eval.run.tempfile.gettempdir", return_value=str(tmp_path)):
        run_root = create_run_root()

    assert run_root.parent == tmp_path
    assert run_root.name.startswith("run-")


def test_create_run_root_uses_the_explicit_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    override = tmp_path / "override"
    monkeypatch.setenv("SKILL_EVALUATION_RUN_ROOT", str(override))

    with mock.patch(
        "output_eval.run.tempfile.gettempdir", return_value=str(tmp_path / "native")
    ):
        run_root = create_run_root()

    assert run_root.parent == override
    assert run_root.name.startswith("run-")


def repeat_result(
    *,
    state: ResultState = ResultState.PASS,
    load: LoadState = LoadState.LOADED,
    duration: float = 1.0,
    assertions: tuple[AssertionResult, ...] = (),
    note: str | None = None,
    error: str | None = None,
    diagnostics: tuple[str, ...] = (),
) -> RepeatResult:
    return RepeatResult(
        state=state,
        load=load,
        duration=duration,
        assertions=assertions,
        note=note,
        error=error,
        diagnostics=diagnostics,
    )


def test_keeps_repeat_results_in_order_and_sums_their_durations() -> None:
    first = repeat_result(duration=1.25)
    second = repeat_result(duration=2.5)

    result = CaseResult(case_id="summarize-invoice", runs=(first, second))

    assert result.case_id == "summarize-invoice"
    assert result.runs == (first, second)
    assert result.duration == 3.75


def test_passes_only_when_every_run_passed() -> None:
    result = CaseResult(
        case_id="summarize-invoice",
        runs=(
            repeat_result(state=ResultState.PASS),
            repeat_result(state=ResultState.PASS),
        ),
    )

    assert result.state is ResultState.PASS


def test_fails_when_every_run_is_decisive_and_one_failed() -> None:
    result = CaseResult(
        case_id="summarize-invoice",
        runs=(
            repeat_result(state=ResultState.PASS),
            repeat_result(state=ResultState.FAIL),
        ),
    )

    assert result.state is ResultState.FAIL


@pytest.mark.parametrize(
    "states",
    [
        pytest.param(
            (ResultState.ERROR, ResultState.FAIL),
            id="states=(ERROR, FAIL)",
        ),
        pytest.param(
            (ResultState.FAIL, ResultState.ERROR),
            id="states=(FAIL, ERROR)",
        ),
        pytest.param(
            (ResultState.PASS, ResultState.ERROR),
            id="states=(PASS, ERROR)",
        ),
    ],
)
def test_error_outranks_failure_and_pass(states) -> None:
    result = CaseResult(
        case_id="summarize-invoice",
        runs=tuple(repeat_result(state=state) for state in states),
    )

    assert result.state is ResultState.ERROR


def test_loads_only_when_every_run_loaded() -> None:
    loaded = CaseResult(
        case_id="summarize-invoice",
        runs=(
            repeat_result(load=LoadState.LOADED),
            repeat_result(load=LoadState.LOADED),
        ),
    )
    partly_errored = CaseResult(
        case_id="summarize-invoice",
        runs=(
            repeat_result(load=LoadState.LOADED),
            repeat_result(load=LoadState.ERROR),
        ),
    )

    assert loaded.load is LoadState.LOADED
    assert partly_errored.load is LoadState.ERROR


def test_case_result_rejects_an_empty_repeat_tuple() -> None:
    with pytest.raises(ValueError):
        CaseResult(case_id="summarize-invoice", runs=())


def test_matched_counts_only_passing_repeats() -> None:
    result = CaseResult(
        case_id="summarize-invoice",
        runs=(
            repeat_result(state=ResultState.PASS),
            repeat_result(state=ResultState.FAIL),
            repeat_result(state=ResultState.ERROR),
            repeat_result(state=ResultState.PASS),
        ),
    )

    assert result.matched == 2


def test_repeat_result_carries_its_detail_fields() -> None:
    assertion = AssertionResult(name="output-states-total", value=True)
    result = repeat_result(
        assertions=(assertion,),
        note="a note",
        error="an error",
        diagnostics=("a diagnostic",),
    )

    assert result.assertions == (assertion,)
    assert result.note == "a note"
    assert result.error == "an error"
    assert result.diagnostics == ("a diagnostic",)
