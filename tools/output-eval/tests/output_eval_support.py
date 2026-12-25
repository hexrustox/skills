"""Shared helpers for CLI tests."""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest import mock

from opencode_adapter import read_version as _read_opencode_version
from output_eval.cli import main

SCRIPT = Path(sys.executable).with_name("output-eval")

_opencode_versions: dict[str, str] = {}


def _cached_opencode_version() -> str:
    """Read the OpenCode version once per fake version instead of once per evaluate."""
    key = os.environ.get("FAKE_OPENCODE_VERSION", "")
    if key not in _opencode_versions:
        _opencode_versions[key] = _read_opencode_version()
    return _opencode_versions[key]


DEFAULT_FEEDBACK_TEXT = """\
# Summary

One case passed.

# Case Evidence

The case is checked in.

# Skill Defects

None.

# Eval Defects

None.

# Recommended Next Step

None.
"""

FAKE_OPENCODE_SCRIPT = """\
import json
import os
import signal
import sys
import time
from pathlib import Path


arguments = sys.argv[1:]
if arguments == ["--version"]:
    sys.stdout.write(os.environ.get("FAKE_OPENCODE_VERSION", "fake-opencode 9.9.9"))
    raise SystemExit(0)

marker = os.environ.get("FAKE_OPENCODE_MARKER")
if marker:
    Path(marker).touch()

cwd = Path.cwd()
prompt = sys.stdin.read()
capture = Path(os.environ.get("FAKE_OPENCODE_CAPTURE_DIR", cwd))
capture.mkdir(parents=True, exist_ok=True)

agent = ""
if "--agent" in arguments:
    index = arguments.index("--agent")
    if index + 1 < len(arguments):
        agent = arguments[index + 1]

if cwd.name == "workspace":
    role = "target"
    case_id = cwd.parent.name
    suffix = ""
elif (cwd / ".harness").is_dir():
    role = "feedback"
    case_id = "feedback"
    suffix = ""
else:
    role = "grader"
    case_id = cwd.name
    suffix = ".grader"

timeline_path = os.environ.get("FAKE_OPENCODE_TIMELINE")


def log_timeline(phase):
    if timeline_path:
        with open(timeline_path, "a", encoding="utf-8") as timeline:
            timeline.write(
                json.dumps(
                    {
                        "phase": phase,
                        "pid": os.getpid(),
                        "role": role,
                        "case_id": case_id,
                        "time": time.time(),
                    }
                )
                + "\\n"
            )


log_timeline("start")
(capture / f"{case_id}{suffix}.json").write_text(
    json.dumps(
        {
            "arguments": arguments,
            "agent": agent,
            "role": role,
            "cwd": str(cwd),
            "pwd": os.environ.get("PWD"),
            "pid": os.getpid(),
        }
    ),
    encoding="utf-8",
)
(capture / f"{case_id}{suffix}.stdin.txt").write_text(prompt, encoding="utf-8")
with (capture / "calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(
        json.dumps(
            {
                "role": role,
                "case_id": case_id,
                "agent": agent,
                "arguments": arguments,
                "cwd": str(cwd),
            }
        )
        + "\\n"
    )

spec = {}
spec_path = os.environ.get("FAKE_OPENCODE_SPEC")
if spec_path:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
if role == "grader":
    response = spec.get("graders", {}).get(case_id, spec.get("default_grader", {}))
elif role == "feedback":
    response = spec.get("feedback", spec.get("default_feedback", {}))
else:
    response = spec.get("cases", {}).get(case_id, spec.get("default", {}))


barrier = response.get("barrier")
if barrier:
    barrier_directory = capture / "barriers" / barrier["name"]
    barrier_directory.mkdir(parents=True, exist_ok=True)
    (barrier_directory / f"{role}-{case_id}-{os.getpid()}").touch()
    deadline = time.monotonic() + float(barrier.get("timeout", 10))
    while len(list(barrier_directory.iterdir())) < int(barrier["count"]):
        if time.monotonic() >= deadline:
            sys.stderr.write(f"barrier {barrier['name']} timed out\\n")
            sys.stderr.flush()
            log_timeline("end")
            raise SystemExit(97)
        time.sleep(0.02)


sigterm_marker = capture / f"{case_id}{suffix}.sigterm.txt"


def handle_sigterm(signum, frame):
    sigterm_marker.write_text("SIGTERM\\n", encoding="utf-8")
    if not response.get("ignore_sigterm"):
        raise SystemExit(143)


signal.signal(signal.SIGTERM, handle_sigterm)
if "stdout_before_sleep" in response:
    sys.stdout.write(response["stdout_before_sleep"])
    sys.stdout.flush()
if "stderr_before_sleep" in response:
    sys.stderr.write(response["stderr_before_sleep"])
    sys.stderr.flush()
if response.get("sleep"):
    time.sleep(response["sleep"])

if role == "grader":
    grade_path = cwd / "grade.json"
    if grade_path.is_file():
        (capture / f"{case_id}.grade-template.json").write_text(
            grade_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
    if response.get("delete_grade"):
        grade_path.unlink()
    elif "grade_text" in response:
        grade_path.write_text(response["grade_text"], encoding="utf-8")
    elif "grade" in response:
        grade_path.write_text(json.dumps(response["grade"]), encoding="utf-8")
    elif grade_path.is_file():
        template = json.loads(grade_path.read_text(encoding="utf-8"))
        if isinstance(template, dict):
            grade_path.write_text(
                json.dumps({key: True for key in template}), encoding="utf-8"
            )
elif role == "feedback":
    feedback_path = cwd / "feedback.md"
    if response.get("delete_feedback"):
        feedback_path.unlink(missing_ok=True)
    elif "feedback_text" in response:
        feedback_path.write_text(response["feedback_text"], encoding="utf-8")
for name in response.get("delete_files", []):
    path = cwd / name
    path.unlink(missing_ok=True)
for name, content in response.get("write_files", {}).items():
    path = cwd / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
if response.get("replace_cwd_with_symlink"):
    moved = cwd.with_name(f"{cwd.name}-moved")
    os.rename(cwd, moved)
    os.symlink(moved, cwd)
sys.stdout.write(response.get("stdout", ""))
sys.stderr.write(response.get("stderr", ""))
sys.stdout.flush()
sys.stderr.flush()
log_timeline("end")
raise SystemExit(response.get("exit", 0))
"""


def skill_call_stdout(
    skill_id: str,
    *,
    status: str = "completed",
    field: str = "id",
) -> str:
    """Build one JSON transcript line for a skill tool call."""
    state: dict[str, Any] = {
        "status": status,
        "input": {field: skill_id},
        "title": "skill",
        "metadata": {},
        "time": {"start": 0, "end": 1},
    }
    if status == "completed":
        state["output"] = "loaded"
    elif status == "error":
        state["error"] = "denied"
    event = {
        "type": "tool_use",
        "timestamp": 1,
        "sessionID": "ses_evaluation",
        "part": {
            "partID": "prt_skill",
            "sessionID": "ses_evaluation",
            "messageID": "msg_skill",
            "type": "tool",
            "id": "tool_skill",
            "tool": "skill",
            "state": state,
        },
    }
    return json.dumps(event) + "\n"


def text_stdout(
    text: str,
    *,
    message_id: str = "msg_final",
    event_type: str = "text",
) -> str:
    """Build one JSON transcript line for an assistant text chunk."""
    event = {
        "type": event_type,
        "timestamp": 1,
        "sessionID": "ses_evaluation",
        "part": {
            "id": "prt_text",
            "sessionID": "ses_evaluation",
            "messageID": message_id,
            "type": event_type,
            "text": text,
            "time": {"start": 0, "end": 1},
        },
    }
    return json.dumps(event) + "\n"


def max_concurrency(events: list[dict[str, Any]]) -> int:
    """Return the peak number of overlapping start and end events."""
    points = sorted(
        (event["time"], 1 if event["phase"] == "start" else -1) for event in events
    )
    current = peak = 0
    for _, delta in points:
        current += delta
        peak = max(peak, current)
    return peak


@contextlib.contextmanager
def _deadline(command: list[str], timeout: float | None) -> Generator[None, None, None]:
    """Raise TimeoutExpired if an in-process command overruns."""
    if (
        timeout is None
        or not hasattr(signal, "setitimer")
        or threading.current_thread() is not threading.main_thread()
    ):
        yield
        return

    def expire(signum: int, frame: Any) -> None:
        raise subprocess.TimeoutExpired(command, timeout)

    previous_handler = signal.signal(signal.SIGALRM, expire)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, *previous_timer)
        signal.signal(signal.SIGALRM, previous_handler)


def run_cli(
    *arguments: str | Path,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the CLI in-process and capture its output."""
    argv = [str(argument) for argument in arguments]
    command = [str(SCRIPT), *argv]
    stdout = io.StringIO()
    stderr = io.StringIO()
    previous_cwd = os.getcwd()
    environment = (
        contextlib.nullcontext()
        if env is None
        else mock.patch.dict(os.environ, env, clear=True)
    )
    try:
        os.chdir(cwd)
        with (
            environment,
            _deadline(command, timeout),
            mock.patch(
                "opencode_adapter.read_version",
                _cached_opencode_version,
            ),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            try:
                returncode = main(argv)
            except SystemExit as error:
                if error.code is None:
                    returncode = 0
                elif isinstance(error.code, int):
                    returncode = error.code
                else:
                    print(error.code, file=sys.stderr)
                    returncode = 1
    finally:
        os.chdir(previous_cwd)
    return subprocess.CompletedProcess(
        command,
        returncode,
        stdout.getvalue(),
        stderr.getvalue(),
    )


def run_installed_cli(
    *arguments: str | Path,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the installed console script and capture its output."""
    return subprocess.run(
        [str(SCRIPT), *(str(argument) for argument in arguments)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def install_fake_opencode(directory: Path) -> dict[str, str]:
    """Put a model-free OpenCode replacement first on PATH."""
    bin_directory = directory / "bin"
    bin_directory.mkdir(exist_ok=True)
    executable = bin_directory / "opencode"
    executable.write_text(
        f"#!{sys.executable}\n{FAKE_OPENCODE_SCRIPT}",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{bin_directory}{os.pathsep}{os.environ.get('PATH', '')}",
    }


def fake_opencode_environment(directory: Path) -> tuple[Path, dict[str, str]]:
    """Put an OpenCode replacement on PATH that records any launch."""
    marker = directory / "opencode-was-launched"
    env = install_fake_opencode(directory)
    env["FAKE_OPENCODE_MARKER"] = str(marker)
    return marker, env
