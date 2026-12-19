"""Direct tests at the OpenCode adapter transcript seam."""

from __future__ import annotations

import json
import unittest
from typing import Any

from opencode_adapter import (
    OtherSkillCall,
    TranscriptFacts,
    read_transcript,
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


class ReadTranscriptTest(unittest.TestCase):
    def test_empty_transcript_reports_no_facts(self) -> None:
        self.assertEqual(read_transcript("", "target-skill"), TranscriptFacts())

    def test_completed_target_call_is_reported(self) -> None:
        facts = read_transcript(
            transcript(skill_call({"id": "target-skill"})),
            "target-skill",
        )

        self.assertTrue(facts.target_completed)
        self.assertIsNone(facts.target_error)
        self.assertFalse(facts.target_incomplete)
        self.assertEqual(facts.other_skills, ())
        self.assertEqual(facts.run_errors, ())
        self.assertFalse(facts.malformed)
        self.assertEqual(facts.final_output, "")

    def test_target_error_tracks_latest_errored_call(self) -> None:
        facts = read_transcript(
            transcript(
                skill_call({"id": "target-skill"}, status="error", error="first"),
                skill_call(
                    {"id": "target-skill"},
                    status="error",
                    error={"message": "second"},
                ),
            ),
            "target-skill",
        )

        self.assertFalse(facts.target_completed)
        self.assertEqual(facts.target_error, "second")
        self.assertFalse(facts.target_incomplete)

    def test_target_error_falls_back_when_message_is_missing(self) -> None:
        facts = read_transcript(
            transcript(
                skill_call(
                    {"id": "target-skill"},
                    status="error",
                    error={"message": ""},
                )
            ),
            "target-skill",
        )

        self.assertEqual(facts.target_error, "skill call did not complete")

    def test_incomplete_and_unknown_target_statuses_are_reported(self) -> None:
        for status in ("pending", "running", "unknown-status", None, ""):
            with self.subTest(status=status):
                state = {"input": {"id": "target-skill"}}
                if status is not None:
                    state["status"] = status
                event = {
                    "type": "tool_use",
                    "part": {"type": "tool", "tool": "skill", "state": state},
                }

                facts = read_transcript(transcript(event), "target-skill")

                self.assertFalse(facts.target_completed)
                self.assertIsNone(facts.target_error)
                self.assertTrue(facts.target_incomplete)

    def test_legacy_name_identifier_matches_target(self) -> None:
        facts = read_transcript(
            transcript(skill_call({"name": "target-skill"})),
            "target-skill",
        )

        self.assertTrue(facts.target_completed)

    def test_input_with_both_identifier_fields_matches_either(self) -> None:
        for skill_id in ("id-skill", "name-skill"):
            with self.subTest(skill_id=skill_id):
                facts = read_transcript(
                    transcript(skill_call({"id": "id-skill", "name": "name-skill"})),
                    skill_id,
                )

                self.assertTrue(facts.target_completed)

    def test_target_matching_is_exact_and_case_sensitive(self) -> None:
        facts = read_transcript(
            transcript(
                skill_call({"id": "Target-Skill"}),
                skill_call({"id": "target-skill-extra"}),
            ),
            "target-skill",
        )

        self.assertFalse(facts.target_completed)
        self.assertIsNone(facts.target_error)
        self.assertFalse(facts.target_incomplete)

    def test_target_completion_and_error_facts_are_independent(self) -> None:
        facts = read_transcript(
            transcript(
                skill_call({"id": "target-skill"}, status="error", error="denied"),
                skill_call({"id": "target-skill"}, status="completed"),
            ),
            "target-skill",
        )

        self.assertTrue(facts.target_completed)
        self.assertEqual(facts.target_error, "denied")

    def test_other_skills_keep_first_identifier_latest_status_and_order(self) -> None:
        facts = read_transcript(
            transcript(
                skill_call(
                    {"id": "alpha", "name": "alpha-legacy"},
                    status="pending",
                ),
                skill_call({"name": "beta"}, status="error"),
                skill_call({"id": "alpha", "name": "renamed"}, status="completed"),
                skill_call({"id": "gamma"}, status=42),
            ),
            "target-skill",
        )

        self.assertEqual(
            facts.other_skills,
            (
                OtherSkillCall("alpha", "completed"),
                OtherSkillCall("beta", "error"),
                OtherSkillCall("gamma", "unknown"),
            ),
        )

    def test_run_errors_keep_order_and_fall_back_when_message_is_missing(
        self,
    ) -> None:
        facts = read_transcript(
            transcript(
                {"type": "error", "error": "first"},
                {"type": "error", "error": {"message": "second"}},
                {"type": "error"},
                {"type": "error", "error": ""},
            ),
            "target-skill",
        )

        self.assertEqual(
            facts.run_errors,
            (
                "first",
                "second",
                "OpenCode reported an error",
                "OpenCode reported an error",
            ),
        )

    def test_malformed_lines_and_events_are_reported_without_raising(self) -> None:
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
                facts = read_transcript(line, "target-skill")

                self.assertTrue(facts.malformed)
                self.assertFalse(facts.target_completed)
                self.assertIsNone(facts.target_error)
                self.assertFalse(facts.target_incomplete)
                self.assertEqual(facts.other_skills, ())
                self.assertEqual(facts.run_errors, ())
                self.assertEqual(facts.final_output, "")

    def test_malformed_lines_before_and_after_completed_target_are_reported(
        self,
    ) -> None:
        facts = read_transcript(
            transcript(
                "not json",
                skill_call({"id": "target-skill"}),
                skill_call({}),
            ),
            "target-skill",
        )

        self.assertTrue(facts.malformed)
        self.assertTrue(facts.target_completed)

    def test_valid_non_skill_and_unknown_events_are_not_malformed(self) -> None:
        facts = read_transcript(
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
            ),
            "target-skill",
        )

        self.assertFalse(facts.malformed)
        self.assertFalse(facts.target_completed)
        self.assertEqual(facts.other_skills, ())
        self.assertEqual(facts.run_errors, ())

    def test_blank_only_transcript_reports_no_facts(self) -> None:
        self.assertEqual(
            read_transcript("\n   \n\t\n", "target-skill"),
            TranscriptFacts(),
        )

    def test_final_output_concatenates_chunks_of_last_message(self) -> None:
        facts = read_transcript(
            transcript(
                text_event("first", "msg-1"),
                text_event("second ", "msg-2"),
                text_event("ignored", "msg-1"),
                text_event("message", "msg-2"),
                text_event("!", "msg-2"),
            ),
            "target-skill",
        )

        self.assertEqual(facts.final_output, "second message!")
        self.assertFalse(facts.malformed)

    def test_final_output_is_empty_without_text_chunks(self) -> None:
        for text in ("", "\n", json.dumps(text_event(""))):
            with self.subTest(text=text):
                facts = read_transcript(text, "target-skill")

                self.assertEqual(facts.final_output, "")
                self.assertFalse(facts.malformed)

    def test_text_parts_without_message_identities_are_ignored(self) -> None:
        facts = read_transcript(
            transcript(
                text_event("no id", None),
                text_event("empty id", ""),
                text_event("numeric id", 7),
                text_event(7, "msg-1"),
                {"type": "text", "part": "not an object"},
                {"type": "text", "part": {"type": "other", "text": "x"}},
                text_event("kept", "msg-2"),
            ),
            "target-skill",
        )

        self.assertEqual(facts.final_output, "kept")
        self.assertFalse(facts.malformed)


if __name__ == "__main__":
    unittest.main()
