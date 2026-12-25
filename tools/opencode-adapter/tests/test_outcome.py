"""Direct tests at the OpenCode run outcome seam."""

from __future__ import annotations

import json
from typing import Any

import pytest
from opencode_adapter import (
    OpenCodeRunOutcome,
    OtherSkillCall,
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


def test_no_target_call_produces_absent_result() -> None:
    outcome = interpret_run(captured_run(), "target-skill")

    assert outcome.target_call == TargetCallResult.ABSENT
    assert outcome.target_error is None


def test_completed_target_call_produces_completed_result() -> None:
    outcome = interpret_run(
        captured_run(transcript(skill_call({"id": "target-skill"}))),
        "target-skill",
    )

    assert outcome.target_call == TargetCallResult.COMPLETED
    assert outcome.target_error is None
    assert outcome.other_skills == ()
    assert outcome.run_errors == ()
    assert not outcome.malformed
    assert outcome.final_output == ""


def test_target_error_produces_error_result_with_message() -> None:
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

    assert outcome.target_call == TargetCallResult.ERROR
    assert outcome.target_error == "permission denied"


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("pending", id="pending"),
        pytest.param("running", id="running"),
        pytest.param("unknown-status", id="unknown-status"),
        pytest.param(None, id="none"),
        pytest.param("", id="empty"),
    ],
)
def test_incomplete_target_call_produces_incomplete_result(
    status: str | None,
) -> None:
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

    assert outcome.target_call == TargetCallResult.INCOMPLETE
    assert outcome.target_error is None


@pytest.mark.parametrize(
    "events",
    [
        pytest.param(
            (
                skill_call({"id": "target-skill"}, status="error", error="denied"),
                skill_call({"id": "target-skill"}, status="completed"),
            ),
            id="error-then-completed",
        ),
        pytest.param(
            (
                skill_call({"id": "target-skill"}, status="completed"),
                skill_call({"id": "target-skill"}, status="error", error="denied"),
            ),
            id="completed-then-error",
        ),
    ],
)
def test_target_error_outranks_completed_call_in_either_event_order(
    events: tuple[Any, ...],
) -> None:
    outcome = interpret_run(
        captured_run(transcript(*events)),
        "target-skill",
    )

    assert outcome.target_call == TargetCallResult.ERROR
    assert outcome.target_error == "denied"


def test_completed_call_outranks_incomplete_call() -> None:
    outcome = interpret_run(
        captured_run(
            transcript(
                skill_call({"id": "target-skill"}, status="running"),
                skill_call({"id": "target-skill"}, status="completed"),
            )
        ),
        "target-skill",
    )

    assert outcome.target_call == TargetCallResult.COMPLETED


def test_target_error_tracks_latest_errored_call() -> None:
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

    assert outcome.target_call == TargetCallResult.ERROR
    assert outcome.target_error == "second"


def test_target_error_message_falls_back_when_missing() -> None:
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

    assert outcome.target_error == "skill call did not complete"


def test_legacy_name_identifier_matches_target() -> None:
    outcome = interpret_run(
        captured_run(transcript(skill_call({"name": "target-skill"}))),
        "target-skill",
    )

    assert outcome.target_call == TargetCallResult.COMPLETED


@pytest.mark.parametrize("skill_id", ["id-skill", "name-skill"])
def test_input_with_both_identifier_fields_matches_either(skill_id: str) -> None:
    outcome = interpret_run(
        captured_run(transcript(skill_call({"id": "id-skill", "name": "name-skill"}))),
        skill_id,
    )

    assert outcome.target_call == TargetCallResult.COMPLETED


def test_target_matching_is_exact_and_case_sensitive() -> None:
    outcome = interpret_run(
        captured_run(
            transcript(
                skill_call({"id": "Target-Skill"}),
                skill_call({"id": "target-skill-extra"}),
            )
        ),
        "target-skill",
    )

    assert outcome.target_call == TargetCallResult.ABSENT


def test_timeout_after_completed_call_preserves_both_facts() -> None:
    timeout = TimeoutObservation(limit=30, termination=Termination.SIGTERM)
    outcome = interpret_run(
        captured_run(
            transcript(skill_call({"id": "target-skill"})),
            returncode=143,
            timed_out=True,
        ),
        "target-skill",
    )

    assert outcome.target_call == TargetCallResult.COMPLETED
    assert outcome.timeout == timeout
    assert outcome.timed_out
    assert outcome.returncode == 143


def test_outcome_without_timeout_exposes_no_timeout_observation() -> None:
    outcome = interpret_run(captured_run(), "target-skill")

    assert outcome.timeout is None
    assert not outcome.timed_out


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        pytest.param("", TargetCallResult.ABSENT, id="absent"),
        pytest.param(
            transcript(skill_call({"id": "target-skill"})),
            TargetCallResult.COMPLETED,
            id="completed",
        ),
        pytest.param(
            transcript(
                skill_call({"id": "target-skill"}, status="error", error="denied")
            ),
            TargetCallResult.ERROR,
            id="error",
        ),
        pytest.param(
            transcript(skill_call({"id": "target-skill"}, status="running")),
            TargetCallResult.INCOMPLETE,
            id="incomplete",
        ),
    ],
)
@pytest.mark.parametrize(
    ("returncode", "timed_out"),
    [
        pytest.param(0, False, id="returncode-0-not-timed-out"),
        pytest.param(1, False, id="returncode-1-not-timed-out"),
        pytest.param(0, True, id="returncode-0-timed-out"),
        pytest.param(137, True, id="returncode-137-timed-out"),
    ],
)
def test_timeout_and_exit_status_do_not_change_target_call_result(
    stdout: str,
    expected: TargetCallResult,
    returncode: int,
    timed_out: bool,
) -> None:
    outcome = interpret_run(
        captured_run(
            stdout,
            returncode=returncode,
            timed_out=timed_out,
        ),
        "target-skill",
    )

    assert outcome.target_call == expected
    assert outcome.returncode == returncode
    assert outcome.timed_out == timed_out


def test_other_skill_calls_keep_first_identifier_latest_status_and_order() -> None:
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

    assert outcome.other_skills == (
        OtherSkillCall("alpha", "completed"),
        OtherSkillCall("beta", "error"),
        OtherSkillCall("gamma", "unknown"),
    )


def test_run_errors_keep_order_and_message_fallbacks() -> None:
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

    assert outcome.run_errors == (
        "first",
        "second",
        "OpenCode reported an error",
        "OpenCode reported an error",
    )


_MALFORMED_TRANSCRIPTS = [
    pytest.param("not json", id="not-json"),
    pytest.param("[1, 2]", id="json-array"),
    pytest.param('"text"', id="json-string"),
    pytest.param("42", id="json-number"),
    pytest.param("null", id="json-null"),
    pytest.param(json.dumps({}), id="empty-object"),
    pytest.param(json.dumps({"type": ""}), id="empty-event-type"),
    pytest.param(json.dumps({"type": 7}), id="non-string-event-type"),
    pytest.param(json.dumps({"type": "tool_use"}), id="tool-use-missing-part"),
    pytest.param(
        json.dumps({"type": "tool_use", "part": "x"}),
        id="tool-use-part-string",
    ),
    pytest.param(
        json.dumps({"type": "tool_use", "part": {"type": "text"}}),
        id="tool-use-part-wrong-type",
    ),
    pytest.param(
        json.dumps({"type": "tool_use", "part": {"type": "tool"}}),
        id="skill-missing-tool-name",
    ),
    pytest.param(
        json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": ""}}),
        id="skill-empty-tool-name",
    ),
    pytest.param(
        json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": 7}}),
        id="skill-non-string-tool-name",
    ),
    pytest.param(
        json.dumps({"type": "tool_use", "part": {"type": "tool", "tool": "skill"}}),
        id="skill-missing-state",
    ),
    pytest.param(
        json.dumps(
            {
                "type": "tool_use",
                "part": {"type": "tool", "tool": "skill", "state": "x"},
            }
        ),
        id="skill-non-object-state",
    ),
    pytest.param(json.dumps(skill_call(None)), id="skill-null-input"),
    pytest.param(json.dumps(skill_call({})), id="skill-empty-input-object"),
    pytest.param(json.dumps(skill_call({"id": ""})), id="skill-empty-id"),
    pytest.param(json.dumps(skill_call({"name": 7})), id="skill-numeric-name"),
]


@pytest.mark.parametrize("line", _MALFORMED_TRANSCRIPTS)
def test_malformed_lines_and_events_are_observations_without_raising(
    line: str,
) -> None:
    outcome = interpret_run(captured_run(line), "target-skill")

    assert outcome.malformed
    assert outcome.target_call == TargetCallResult.ABSENT
    assert outcome.target_error is None
    assert outcome.other_skills == ()
    assert outcome.run_errors == ()
    assert outcome.final_output == ""


def test_malformed_lines_before_and_after_completed_target_are_reported() -> None:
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

    assert outcome.malformed
    assert outcome.target_call == TargetCallResult.COMPLETED


def test_valid_non_skill_and_unknown_events_are_not_malformed() -> None:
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

    assert not outcome.malformed
    assert outcome.target_call == TargetCallResult.ABSENT
    assert outcome.other_skills == ()
    assert outcome.run_errors == ()


def test_final_output_concatenates_chunks_of_last_message() -> None:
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

    assert outcome.final_output == "second message!"
    assert not outcome.malformed


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("\n", id="newline"),
        pytest.param(json.dumps(text_event("")), id="empty-text-event"),
    ],
)
def test_final_output_is_empty_without_text_chunks(text: str) -> None:
    outcome = interpret_run(captured_run(text), "target-skill")

    assert outcome.final_output == ""
    assert not outcome.malformed


def test_text_parts_without_message_identities_are_ignored() -> None:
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

    assert outcome.final_output == "kept"
    assert not outcome.malformed


def test_timed_out_cannot_be_set_independently_on_outcome() -> None:
    kwargs: Any = {
        "target_call": TargetCallResult.ABSENT,
        "timed_out": True,
    }
    with pytest.raises(TypeError):
        OpenCodeRunOutcome(**kwargs)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("\n   \n\t\n", id="blank-lines"),
    ],
)
def test_empty_and_blank_transcripts_produce_empty_observations(text: str) -> None:
    outcome = interpret_run(captured_run(text), "target-skill")

    assert outcome == OpenCodeRunOutcome(
        target_call=TargetCallResult.ABSENT,
        timeout=None,
        returncode=0,
    )
