"""Tests for shared repeat planning through its public interface."""

from __future__ import annotations

from typing import Any, cast

import pytest
from skill_repeats import (
    PlannedRepeat,
    RepeatPlan,
    RepeatPlanError,
    parse_positive_count,
    plan_repeats,
    validate_positive_count,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1", 1),
        ("2", 2),
        ("17", 17),
    ],
    ids=["text=1", "text=2", "text=17"],
)
def test_parse_positive_count_accepts_positive_integers(
    text: str, expected: int
) -> None:
    assert parse_positive_count(text) == expected


@pytest.mark.parametrize(
    "text",
    ["many", "1.5", ""],
    ids=["text=many", "text=1.5", "text=''"],
)
def test_parse_positive_count_rejects_non_integers(text: str) -> None:
    with pytest.raises(RepeatPlanError) as caught:
        parse_positive_count(text)

    assert "integer" in str(caught.value)


@pytest.mark.parametrize(
    "text",
    ["0", "-1"],
    ids=["text=0", "text=-1"],
)
def test_parse_positive_count_rejects_non_positive_integers(text: str) -> None:
    with pytest.raises(RepeatPlanError) as caught:
        parse_positive_count(text)

    assert "greater than zero" in str(caught.value)


def test_validate_positive_count_accepts_positive_integers() -> None:
    assert validate_positive_count(1) == 1
    assert validate_positive_count(9) == 9


@pytest.mark.parametrize(
    "value",
    [True, False, 1.5, "2"],
    ids=["value=True", "value=False", "value=1.5", "value='2'"],
)
def test_validate_positive_count_rejects_non_whole_numbers(value: object) -> None:
    with pytest.raises(RepeatPlanError) as caught:
        validate_positive_count(cast(Any, value))

    assert "integer" in str(caught.value)


@pytest.mark.parametrize(
    "value",
    [0, -1],
    ids=["value=0", "value=-1"],
)
def test_validate_positive_count_rejects_non_positive_integers(value: int) -> None:
    with pytest.raises(RepeatPlanError) as caught:
        validate_positive_count(value)

    assert "greater than zero" in str(caught.value)


def test_validate_positive_count_names_the_invalid_count() -> None:
    with pytest.raises(RepeatPlanError) as caught:
        validate_positive_count(0, name="repeats")

    assert str(caught.value) == "repeats must be greater than zero"


def test_plan_expands_cases_then_repeats_with_directory_names() -> None:
    plan = plan_repeats(["alpha", "beta"], repeats=3)

    assert plan == RepeatPlan(
        entries=(
            PlannedRepeat("alpha", 1, "alpha"),
            PlannedRepeat("alpha", 2, "alpha-2"),
            PlannedRepeat("alpha", 3, "alpha-3"),
            PlannedRepeat("beta", 1, "beta"),
            PlannedRepeat("beta", 2, "beta-2"),
            PlannedRepeat("beta", 3, "beta-3"),
        ),
        workers=1,
    )


def test_single_repeat_keeps_unsuffixed_directory_names() -> None:
    plan = plan_repeats(["alpha", "beta"])

    assert plan.entries == (
        PlannedRepeat("alpha", 1, "alpha"),
        PlannedRepeat("beta", 1, "beta"),
    )


def test_jobs_mode_uses_the_requested_jobs_value() -> None:
    plan = plan_repeats(["alpha", "beta"], repeats=3, jobs=4)

    assert plan.workers == 4


def test_default_jobs_runs_one_worker() -> None:
    plan = plan_repeats(["alpha", "beta"], repeats=3)

    assert plan.workers == 1


def test_parallel_mode_uses_cases_times_repeats() -> None:
    plan = plan_repeats(["alpha", "beta"], repeats=3, parallel=True)

    assert plan.workers == 6


def test_parallel_mode_accepts_the_default_jobs_value() -> None:
    plan = plan_repeats(["alpha"], repeats=2, jobs=1, parallel=True)

    assert plan.workers == 2


def test_parallel_mode_rejects_empty_cases_as_non_positive_workers() -> None:
    with pytest.raises(RepeatPlanError) as caught:
        plan_repeats([], repeats=2, parallel=True)

    assert "workers" in str(caught.value)
    assert "greater than zero" in str(caught.value)


def test_parallel_mode_rejects_a_non_default_jobs_value() -> None:
    with pytest.raises(RepeatPlanError) as caught:
        plan_repeats(["alpha"], repeats=2, jobs=2, parallel=True)

    assert "parallel" in str(caught.value)
    assert "jobs" in str(caught.value)


@pytest.mark.parametrize(
    "value",
    [0, -1],
    ids=["value=0", "value=-1"],
)
def test_plan_rejects_non_positive_repeats(value: int) -> None:
    with pytest.raises(RepeatPlanError) as caught:
        plan_repeats(["alpha"], repeats=value)

    assert "repeats" in str(caught.value)
    assert "greater than zero" in str(caught.value)


@pytest.mark.parametrize(
    "value",
    [0, -1],
    ids=["value=0", "value=-1"],
)
def test_plan_rejects_non_positive_jobs(value: int) -> None:
    with pytest.raises(RepeatPlanError) as caught:
        plan_repeats(["alpha"], jobs=value)

    assert "jobs" in str(caught.value)
    assert "greater than zero" in str(caught.value)


def test_generated_directory_name_collision_is_rejected_with_shared_message() -> None:
    with pytest.raises(RepeatPlanError) as caught:
        plan_repeats(["first", "first-2"], repeats=2)

    assert (
        str(caught.value) == "generated directory names collide: first-2; "
        "rename case IDs so no ID is another ID plus a repeat suffix"
    )


def test_collision_message_sorts_every_colliding_name() -> None:
    with pytest.raises(RepeatPlanError) as caught:
        plan_repeats(["a", "a-2", "a-2-2"], repeats=2)

    assert (
        str(caught.value) == "generated directory names collide: a-2, a-2-2; "
        "rename case IDs so no ID is another ID plus a repeat suffix"
    )


def test_repeat_suffix_named_cases_do_not_collide_without_repeats() -> None:
    plan = plan_repeats(["first", "first-2"])

    assert [entry.directory_name for entry in plan.entries] == ["first", "first-2"]
