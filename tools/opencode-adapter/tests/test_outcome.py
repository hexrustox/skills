"""Direct tests at the OpenCode run outcome seam."""

from __future__ import annotations

import json
import unittest
from typing import Any

from opencode_adapter import (
    OpenCodeRunOutcome,
    OtherSkillCall,
    ProcessRun,
    RoleRun,
    TargetCallResult,
    Termination,
    TimeoutObservation,
    interpret_run,
)


def skill_call(
    skill_input: Any,
    *,
    status: Any = "completed",
    error: Any = None,
) -> dict[str, Any]:
    state: dict[str, Any] = {"status": status, "input": skill_input}
    if error is not None:
        state["error"] = error
    return {
        "type": "tool_use",
        "part": {"type": "tool", "tool": "skill", "state": state},
    }


def transcript(*events: Any) -> str:
    return "\n".join(
        event if isinstance(event, str) else json.dumps(event) for event in events
    )


def text_event(
    text: Any,
    message_id: Any = "msg-1",
    *,
    part_type: str = "text",
) -> dict[str, Any]:
    part: dict[str, Any] = {"type": part_type, "text": text}
    if message_id is not None:
        part["messageID"] = message_id
    return {"type": "text", "part": part}


def captured_run(
    stdout: str = "",
    *,
    returncode: int = 0,
    timed_out: bool = False,
) -> RoleRun:
    return RoleRun(
        returncode=returncode,
        stdout=stdout,
        stderr="",
        timeout=(
            TimeoutObservation(limit=30, termination=Termination.SIGTERM)
            if timed_out
            else None
        ),
    )


class TargetCallClassificationTest(unittest.TestCase):
    def test_no_target_call_produces_absent_result(self) -> None:
        outcome = interpret_run(captured_run(), "target-skill")

        self.assertEqual(outcome.target_call, TargetCallResult.ABSENT)
        self.assertIsNone(outcome.target_error)

    def test_completed_target_call_produces_completed_result(self) -> None:
        outcome = interpret_run(
            captured_run(transcript(skill_call({"id": "target-skill"}))),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)
        self.assertIsNone(outcome.target_error)
        self.assertEqual(outcome.other_skills, ())
        self.assertEqual(outcome.run_errors, ())
        self.assertFalse(outcome.malformed)
        self.assertEqual(outcome.final_output, "")

    def test_target_error_produces_error_result_with_message(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    skill_call(
                        {"id": "target-skill"},
                        status="error",
                        error={"message": "permission denied"},
                    )
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.ERROR)
        self.assertEqual(outcome.target_error, "permission denied")

    def test_incomplete_target_call_produces_incomplete_result(self) -> None:
        for status in ("pending", "running", "unknown-status", None, ""):
            with self.subTest(status=status):
                state: dict[str, Any] = {"input": {"id": "target-skill"}}
                if status is not None:
                    state["status"] = status
                event = {
                    "type": "tool_use",
                    "part": {"type": "tool", "tool": "skill", "state": state},
                }

                outcome = interpret_run(
                    captured_run(transcript(event)),
                    "target-skill",
                )

                self.assertEqual(outcome.target_call, TargetCallResult.INCOMPLETE)
                self.assertIsNone(outcome.target_error)

    def test_target_error_outranks_completed_call_in_either_event_order(self) -> None:
        error_call = skill_call({"id": "target-skill"}, status="error", error="denied")
        completed_call = skill_call({"id": "target-skill"}, status="completed")
        for events in ((error_call, completed_call), (completed_call, error_call)):
            with self.subTest(events=events):
                outcome = interpret_run(
                    captured_run(transcript(*events)),
                    "target-skill",
                )

                self.assertEqual(outcome.target_call, TargetCallResult.ERROR)
                self.assertEqual(outcome.target_error, "denied")

    def test_completed_call_outranks_incomplete_call(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    skill_call({"id": "target-skill"}, status="running"),
                    skill_call({"id": "target-skill"}, status="completed"),
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)

    def test_target_error_tracks_latest_errored_call(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    skill_call({"id": "target-skill"}, status="error", error="first"),
                    skill_call(
                        {"id": "target-skill"},
                        status="error",
                        error={"message": "second"},
                    ),
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.ERROR)
        self.assertEqual(outcome.target_error, "second")

    def test_target_error_message_falls_back_when_missing(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    skill_call(
                        {"id": "target-skill"},
                        status="error",
                        error={"message": ""},
                    )
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.target_error, "skill call did not complete")

    def test_legacy_name_identifier_matches_target(self) -> None:
        outcome = interpret_run(
            captured_run(transcript(skill_call({"name": "target-skill"}))),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)

    def test_input_with_both_identifier_fields_matches_either(self) -> None:
        for skill_id in ("id-skill", "name-skill"):
            with self.subTest(skill_id=skill_id):
                outcome = interpret_run(
                    captured_run(
                        transcript(skill_call({"id": "id-skill", "name": "name-skill"}))
                    ),
                    skill_id,
                )

                self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)

    def test_target_matching_is_exact_and_case_sensitive(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    skill_call({"id": "Target-Skill"}),
                    skill_call({"id": "target-skill-extra"}),
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.ABSENT)


class ProcessFactIndependenceTest(unittest.TestCase):
    def test_timeout_after_completed_call_preserves_both_facts(self) -> None:
        timeout = TimeoutObservation(limit=30, termination=Termination.SIGTERM)
        outcome = interpret_run(
            captured_run(
                transcript(skill_call({"id": "target-skill"})),
                returncode=143,
                timed_out=True,
            ),
            "target-skill",
        )

        self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)
        self.assertEqual(outcome.timeout, timeout)
        self.assertTrue(outcome.timed_out)
        self.assertEqual(outcome.returncode, 143)

    def test_outcome_without_timeout_exposes_no_timeout_observation(self) -> None:
        outcome = interpret_run(captured_run(), "target-skill")

        self.assertIsNone(outcome.timeout)
        self.assertFalse(outcome.timed_out)

    def test_timeout_and_exit_status_do_not_change_target_call_result(self) -> None:
        cases = [
            ("", TargetCallResult.ABSENT),
            (
                transcript(skill_call({"id": "target-skill"})),
                TargetCallResult.COMPLETED,
            ),
            (
                transcript(
                    skill_call({"id": "target-skill"}, status="error", error="denied")
                ),
                TargetCallResult.ERROR,
            ),
            (
                transcript(skill_call({"id": "target-skill"}, status="running")),
                TargetCallResult.INCOMPLETE,
            ),
        ]
        for stdout, expected in cases:
            for returncode, timed_out in (
                (0, False),
                (1, False),
                (0, True),
                (137, True),
            ):
                with self.subTest(
                    expected=expected,
                    returncode=returncode,
                    timed_out=timed_out,
                ):
                    outcome = interpret_run(
                        captured_run(
                            stdout,
                            returncode=returncode,
                            timed_out=timed_out,
                        ),
                        "target-skill",
                    )

                    self.assertEqual(outcome.target_call, expected)
                    self.assertEqual(outcome.returncode, returncode)
                    self.assertEqual(outcome.timed_out, timed_out)

    def test_process_run_is_accepted_as_a_captured_run(self) -> None:
        timeout = TimeoutObservation(limit=30, termination=Termination.SIGKILL)
        run = ProcessRun(
            returncode=2,
            stdout=transcript(skill_call({"id": "target-skill"})),
            stderr="",
            timeout=timeout,
        )

        outcome = interpret_run(run, "target-skill")

        self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)
        self.assertEqual(outcome.timeout, timeout)
        self.assertTrue(outcome.timed_out)
        self.assertEqual(outcome.returncode, 2)


class ObservationTest(unittest.TestCase):
    def test_other_skill_calls_keep_first_identifier_latest_status_and_order(
        self,
    ) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    skill_call(
                        {"id": "alpha", "name": "alpha-legacy"},
                        status="pending",
                    ),
                    skill_call({"name": "beta"}, status="error"),
                    skill_call({"id": "alpha", "name": "renamed"}, status="completed"),
                    skill_call({"id": "gamma"}, status=42),
                )
            ),
            "target-skill",
        )

        self.assertEqual(
            outcome.other_skills,
            (
                OtherSkillCall("alpha", "completed"),
                OtherSkillCall("beta", "error"),
                OtherSkillCall("gamma", "unknown"),
            ),
        )

    def test_run_errors_keep_order_and_message_fallbacks(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    {"type": "error", "error": "first"},
                    {"type": "error", "error": {"message": "second"}},
                    {"type": "error"},
                    {"type": "error", "error": ""},
                )
            ),
            "target-skill",
        )

        self.assertEqual(
            outcome.run_errors,
            (
                "first",
                "second",
                "OpenCode reported an error",
                "OpenCode reported an error",
            ),
        )

    def test_malformed_lines_and_events_are_observations_without_raising(self) -> None:
        malformed_inputs = [
            "not json",
            "[1, 2]",
            '"text"',
            "42",
            "null",
            json.dumps({}),
            json.dumps({"type": ""}),
            json.dumps({"type": 7}),
            json.dumps({"type": "tool_use"}),
            json.dumps({"type": "tool_use", "part": "x"}),
            json.dumps({"type": "tool_use", "part": {"type": "text"}}),
            json.dumps({"type": "tool_use", "part": {"type": "tool"}}),
            json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": ""}}),
            json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": 7}}),
            json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "skill"}}),
            json.dumps(
                {
                    "type": "tool_use",
                    "part": {"type": "tool", "tool": "skill", "state": "x"},
                }
            ),
            json.dumps(skill_call(None)),
            json.dumps(skill_call({})),
            json.dumps(skill_call({"id": ""})),
            json.dumps(skill_call({"name": 7})),
        ]
        for line in malformed_inputs:
            with self.subTest(line=line):
                outcome = interpret_run(captured_run(line), "target-skill")

                self.assertTrue(outcome.malformed)
                self.assertEqual(outcome.target_call, TargetCallResult.ABSENT)
                self.assertIsNone(outcome.target_error)
                self.assertEqual(outcome.other_skills, ())
                self.assertEqual(outcome.run_errors, ())
                self.assertEqual(outcome.final_output, "")

    def test_malformed_lines_before_and_after_completed_target_are_reported(
        self,
    ) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    "not json",
                    skill_call({"id": "target-skill"}),
                    skill_call({}),
                )
            ),
            "target-skill",
        )

        self.assertTrue(outcome.malformed)
        self.assertEqual(outcome.target_call, TargetCallResult.COMPLETED)

    def test_valid_non_skill_and_unknown_events_are_not_malformed(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    "",
                    "   ",
                    {"type": "step_finish"},
                    {
                        "type": "tool_use",
                        "part": {
                            "type": "tool",
                            "tool": "bash",
                            "state": {"status": "completed"},
                        },
                    },
                )
            ),
            "target-skill",
        )

        self.assertFalse(outcome.malformed)
        self.assertEqual(outcome.target_call, TargetCallResult.ABSENT)
        self.assertEqual(outcome.other_skills, ())
        self.assertEqual(outcome.run_errors, ())

    def test_final_output_concatenates_chunks_of_last_message(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    text_event("first", "msg-1"),
                    text_event("second ", "msg-2"),
                    text_event("ignored", "msg-1"),
                    text_event("message", "msg-2"),
                    text_event("!", "msg-2"),
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.final_output, "second message!")
        self.assertFalse(outcome.malformed)

    def test_final_output_is_empty_without_text_chunks(self) -> None:
        for text in ("", "\n", json.dumps(text_event(""))):
            with self.subTest(text=text):
                outcome = interpret_run(captured_run(text), "target-skill")

                self.assertEqual(outcome.final_output, "")
                self.assertFalse(outcome.malformed)

    def test_text_parts_without_message_identities_are_ignored(self) -> None:
        outcome = interpret_run(
            captured_run(
                transcript(
                    text_event("no id", None),
                    text_event("empty id", ""),
                    text_event("numeric id", 7),
                    text_event(7, "msg-1"),
                    {"type": "text", "part": "not an object"},
                    {"type": "text", "part": {"type": "other", "text": "x"}},
                    text_event("kept", "msg-2"),
                )
            ),
            "target-skill",
        )

        self.assertEqual(outcome.final_output, "kept")
        self.assertFalse(outcome.malformed)

    def test_timed_out_cannot_be_set_independently_on_outcome(self) -> None:
        kwargs: Any = {
            "target_call": TargetCallResult.ABSENT,
            "timed_out": True,
        }
        with self.assertRaises(TypeError):
            OpenCodeRunOutcome(**kwargs)

    def test_empty_and_blank_transcripts_produce_empty_observations(self) -> None:
        for text in ("", "\n   \n\t\n"):
            with self.subTest(text=text):
                outcome = interpret_run(captured_run(text), "target-skill")

                self.assertEqual(
                    outcome,
                    OpenCodeRunOutcome(
                        target_call=TargetCallResult.ABSENT,
                        timeout=None,
                        returncode=0,
                    ),
                )


if __name__ == "__main__":
    unittest.main()
