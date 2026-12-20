"""Direct tests for the shared report values and formatting seam."""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

from skill_report import (
    CommonSummary,
    Report,
    ReportSection,
    RunRootState,
    SummaryField,
    format_report,
)


def common_summary(
    *,
    run_root_state: RunRootState = RunRootState.KEPT,
    total_duration: float = 1.23456,
) -> CommonSummary:
    return CommonSummary(
        passed=3,
        failed=2,
        errored=1,
        cases=6,
        runs=12,
        skill_id="my-skill",
        case_path=Path("/repo/cases.json"),
        model="test/model",
        opencode_version="opencode 1.2.3",
        total_duration=total_duration,
        run_root=Path("/tmp/runs/run-abc"),
        run_root_state=run_root_state,
    )


class ReportValueTest(unittest.TestCase):
    def test_run_root_states_render_as_kept_and_deleted(self) -> None:
        self.assertEqual(RunRootState.KEPT.value, "kept")
        self.assertEqual(RunRootState.DELETED.value, "deleted")

    def test_report_values_are_immutable(self) -> None:
        section = ReportSection(heading="Feedback", lines=("line",))
        field = SummaryField(label="Grader model", value="test/grader")
        report = Report(
            sections=(section,),
            summary=common_summary(),
            fields=(field,),
            warnings=("cleanup failed",),
        )

        section_value: Any = section
        field_value: Any = field
        report_value: Any = report
        with self.assertRaises(FrozenInstanceError):
            section_value.heading = "Other"
        with self.assertRaises(FrozenInstanceError):
            field_value.value = "3"
        with self.assertRaises(FrozenInstanceError):
            report_value.warnings = ()

    def test_custom_fields_and_warnings_are_optional(self) -> None:
        report = Report(sections=(), summary=common_summary())

        self.assertEqual(report.fields, ())
        self.assertEqual(report.warnings, ())


class FormatReportTest(unittest.TestCase):
    def test_common_summary_uses_canonical_order_and_two_decimal_duration(
        self,
    ) -> None:
        report = Report(sections=(), summary=common_summary(total_duration=1.23456))

        lines = format_report(report).splitlines()

        self.assertEqual(
            lines,
            [
                "Summary:",
                "  Passed: 3",
                "  Failed: 2",
                "  Error: 1",
                "  Cases: 6",
                "  Runs: 12",
                "  Total duration: 1.23s",
                "  Skill: my-skill",
                "  Case path: /repo/cases.json",
                "  Model: test/model",
                "  OpenCode version: opencode 1.2.3",
                "  Run root: /tmp/runs/run-abc (kept)",
            ],
        )

    def test_custom_fields_follow_common_summary_before_terminal_run_root(self) -> None:
        report = Report(
            sections=(),
            summary=common_summary(run_root_state=RunRootState.DELETED),
            fields=(
                SummaryField(label="Grader model", value="test/grader"),
                SummaryField(label="Feedback model", value="test/feedback"),
            ),
        )

        lines = format_report(report).splitlines()

        self.assertLess(
            lines.index("  Case path: /repo/cases.json"),
            lines.index("  Grader model: test/grader"),
        )
        self.assertLess(
            lines.index("  Grader model: test/grader"),
            lines.index("  Feedback model: test/feedback"),
        )
        self.assertLess(
            lines.index("  Feedback model: test/feedback"),
            lines.index("  Run root: /tmp/runs/run-abc (deleted)"),
        )
        self.assertEqual(lines[-1], "  Run root: /tmp/runs/run-abc (deleted)")

    def test_untitled_and_titled_sections_are_separated_by_blank_lines(self) -> None:
        report = Report(
            sections=(
                ReportSection(heading=None, lines=("PASS case-a", "  Note: ok")),
                ReportSection(heading="Feedback", lines=("Looks good.", "Next step.")),
            ),
            summary=common_summary(),
        )

        expected = (
            "PASS case-a\n"
            "  Note: ok\n"
            "\n"
            "Feedback:\n"
            "Looks good.\n"
            "Next step.\n"
            "\n"
            "Summary:\n"
            "  Passed: 3\n"
            "  Failed: 2\n"
            "  Error: 1\n"
            "  Cases: 6\n"
            "  Runs: 12\n"
            "  Total duration: 1.23s\n"
            "  Skill: my-skill\n"
            "  Case path: /repo/cases.json\n"
            "  Model: test/model\n"
            "  OpenCode version: opencode 1.2.3\n"
            "  Run root: /tmp/runs/run-abc (kept)"
        )

        self.assertEqual(format_report(report), expected)

    def test_warnings_are_normalized_one_line_messages_before_summary(self) -> None:
        report = Report(
            sections=(ReportSection(heading=None, lines=("PASS case-a",)),),
            summary=common_summary(),
            warnings=(
                "could not delete probe directory /tmp/a",
                "  could not delete\n run root /tmp/b  ",
            ),
        )

        text = format_report(report)

        self.assertIn(
            "\n\nWarning: could not delete probe directory /tmp/a\n"
            "Warning: could not delete run root /tmp/b\n\nSummary:\n",
            text,
        )
        self.assertNotIn("\n\nWarning:", text.split("\n\nWarning:", 1)[1])

    def test_complete_report_has_no_trailing_extra_line(self) -> None:
        report = Report(
            sections=(
                ReportSection(heading=None, lines=("PASS case-a",)),
                ReportSection(heading="Feedback", lines=("Useful feedback.",)),
            ),
            summary=common_summary(),
            fields=(SummaryField(label="Grader model", value="test/grader"),),
            warnings=("cleanup failed",),
        )

        text = format_report(report)

        self.assertFalse(text.endswith("\n"))
        self.assertTrue(text.endswith("  Run root: /tmp/runs/run-abc (kept)"))
        self.assertEqual(
            text.splitlines()[:12],
            [
                "PASS case-a",
                "",
                "Feedback:",
                "Useful feedback.",
                "",
                "Warning: cleanup failed",
                "",
                "Summary:",
                "  Passed: 3",
                "  Failed: 2",
                "  Error: 1",
                "  Cases: 6",
            ],
        )


if __name__ == "__main__":
    unittest.main()
