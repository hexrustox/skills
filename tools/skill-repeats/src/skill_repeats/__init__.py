"""Plan repeated evaluations and resolve worker counts."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


class RepeatPlanError(Exception):
    """Raised when repeat planning input is invalid."""


@dataclass(frozen=True)
class PlannedRepeat:
    """One case repeat with its generated directory name."""

    case_id: str
    repeat: int
    directory_name: str


@dataclass(frozen=True)
class RepeatPlan:
    """The ordered case-then-repeat entries and resolved worker count."""

    entries: tuple[PlannedRepeat, ...]
    workers: int


def parse_positive_count(value: str, *, name: str | None = None) -> int:
    """Parse a positive whole number from CLI text."""
    prefix = f"{name} " if name else ""
    try:
        number = int(value)
    except ValueError as error:
        raise RepeatPlanError(f"{prefix}must be an integer") from error
    return validate_positive_count(number, name=name)


def validate_positive_count(value: int, *, name: str | None = None) -> int:
    """Return a positive whole-number count or raise a planning error."""
    prefix = f"{name} " if name else ""
    if isinstance(value, bool) or not isinstance(value, int):
        raise RepeatPlanError(f"{prefix}must be an integer")
    if value <= 0:
        raise RepeatPlanError(f"{prefix}must be greater than zero")
    return value


def plan_repeats(
    case_ids: Iterable[str],
    *,
    repeats: int = 1,
    jobs: int = 1,
    parallel: bool = False,
) -> RepeatPlan:
    """Expand ordered case IDs into flat case-then-repeat entries."""
    ordered_case_ids = tuple(case_ids)
    if not ordered_case_ids:
        raise RepeatPlanError("at least one case ID is required")
    repeats = validate_positive_count(repeats, name="repeats")
    jobs = validate_positive_count(jobs, name="jobs")
    if parallel and jobs != 1:
        raise RepeatPlanError(
            "parallel mode cannot be combined with a jobs value other than 1"
        )

    entries = tuple(
        PlannedRepeat(
            case_id=case_id,
            repeat=repeat,
            directory_name=_repeat_directory_name(case_id, repeat),
        )
        for case_id in ordered_case_ids
        for repeat in range(1, repeats + 1)
    )
    names = [entry.directory_name for entry in entries]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        joined = ", ".join(duplicates)
        raise RepeatPlanError(
            f"generated directory names collide: {joined}; "
            "rename case IDs so no ID is another ID plus a repeat suffix"
        )

    workers = len(ordered_case_ids) * repeats if parallel else jobs
    validate_positive_count(workers, name="workers")
    return RepeatPlan(entries=entries, workers=workers)


def _repeat_directory_name(case_id: str, repeat: int) -> str:
    return case_id if repeat == 1 else f"{case_id}-{repeat}"


__all__ = [
    "PlannedRepeat",
    "RepeatPlan",
    "RepeatPlanError",
    "parse_positive_count",
    "plan_repeats",
    "validate_positive_count",
]
