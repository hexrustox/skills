"""Compose and format shared skill evaluation reports."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class RunRootState(StrEnum):
    """Whether an evaluation's run root survived cleanup."""

    KEPT = "kept"
    DELETED = "deleted"


@dataclass(frozen=True)
class ReportSection:
    """One report section with an optional heading and pre-rendered lines."""

    heading: str | None
    lines: tuple[str, ...]


@dataclass(frozen=True)
class CommonSummary:
    """The typed summary values shared by every evaluation report."""

    passed: int
    failed: int
    errored: int
    cases: int
    runs: int
    total_duration: float
    skill_id: str
    case_path: Path
    model: str
    opencode_version: str
    run_root: Path
    run_root_state: RunRootState


@dataclass(frozen=True)
class SummaryField:
    """One tool-specific summary row with a preformatted value."""

    label: str
    value: str


@dataclass(frozen=True)
class Report:
    """The complete data-only report passed to the formatting seam."""

    sections: tuple[ReportSection, ...]
    summary: CommonSummary
    fields: tuple[SummaryField, ...] = ()
    warnings: tuple[str, ...] = ()


def format_report(report: Report) -> str:
    """Render one complete evaluation report."""
    blocks: list[str] = []

    for section in report.sections:
        lines: list[str] = []
        if section.heading is not None:
            lines.append(f"{section.heading}:")
        lines.extend(section.lines)
        if lines:
            blocks.append("\n".join(lines))

    warnings = [
        f"Warning: {' '.join(warning.split())}"
        for warning in report.warnings
        if warning.strip()
    ]
    if warnings:
        blocks.append("\n".join(warnings))

    blocks.append("\n".join(_summary_lines(report.summary, report.fields)))
    return "\n\n".join(blocks)


def _summary_lines(
    summary: CommonSummary,
    fields: tuple[SummaryField, ...],
) -> list[str]:
    lines = [
        "Summary:",
        f"  Passed: {summary.passed}",
        f"  Failed: {summary.failed}",
        f"  Error: {summary.errored}",
        f"  Cases: {summary.cases}",
        f"  Runs: {summary.runs}",
        f"  Total duration: {summary.total_duration:.2f}s",
        f"  Skill: {summary.skill_id}",
        f"  Case path: {summary.case_path}",
        f"  Model: {summary.model}",
        f"  OpenCode version: {summary.opencode_version}",
    ]
    lines.extend(f"  {field.label}: {field.value}" for field in fields)
    lines.append(f"  Run root: {summary.run_root} ({summary.run_root_state.value})")
    return lines


__all__ = [
    "CommonSummary",
    "Report",
    "ReportSection",
    "RunRootState",
    "SummaryField",
    "format_report",
]
