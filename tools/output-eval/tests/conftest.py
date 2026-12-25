"""Shared fixtures for output-eval tests."""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from opencode_adapter import read_version as _read_opencode_version
from output_eval.cli import main
from output_eval.layout import CaseLayout, RunLayout, StagingError
from skill_repeats import PlannedRepeat, plan_repeats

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


def _skill_call_stdout(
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


def _text_stdout(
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


def _max_concurrency(events: list[dict[str, Any]]) -> int:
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


def _run_cli(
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


def _run_installed_cli(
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


def _install_fake_opencode(directory: Path) -> dict[str, str]:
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


def _write_case(
    skill_dir: Path,
    identifier: str = "summarize-invoice",
    *,
    prompt: str = "Summarize the invoice in input.txt.",
    files: str | dict[str, Any] | list[Any] | None = None,
    assertions: str | dict[str, Any] | list[Any] | None = None,
    root: Path | None = None,
) -> Path:
    case = (root or skill_dir / "tests") / identifier
    case.mkdir(parents=True)
    if files is None:
        files = {}
    if assertions is None:
        assertions = {"output-states-total": "The output states the invoice total."}
    (case / "eval.json").write_text(
        json.dumps({"prompt": prompt, "files": files}),
        encoding="utf-8",
    )
    (case / "assertion.json").write_text(
        json.dumps(assertions),
        encoding="utf-8",
    )
    return case


def _write_fixture(case: Path, source: str, content: str = "fixture\n") -> Path:
    path = case / "files" / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _write_raw(path: Path, payload: str | dict[str, Any] | list[Any]) -> None:
    if not isinstance(payload, str):
        payload = json.dumps(payload)
    path.write_text(payload, encoding="utf-8")


def _planned_repeat(
    case_id: str = "summarize-invoice", *, repeats: int = 1
) -> PlannedRepeat:
    return plan_repeats([case_id], repeats=repeats).entries[0]


def _fake_responses_document(
    responses: dict[str, dict[str, Any]] | None = None,
    default: dict[str, Any] | None = None,
    graders: dict[str, dict[str, Any]] | None = None,
    default_grader: dict[str, Any] | None = None,
    feedback: dict[str, Any] | None = None,
    default_feedback: dict[str, Any] | None = None,
) -> dict[str, Any]:
    document: dict[str, Any] = {
        "cases": responses or {},
        "default": default or {},
        "graders": graders or {},
        "default_grader": default_grader or {},
        "default_feedback": (
            default_feedback
            if default_feedback is not None
            else {"feedback_text": DEFAULT_FEEDBACK_TEXT}
        ),
    }
    if feedback is not None:
        document["feedback"] = feedback
    return document


def _write_fake_responses(
    path: Path,
    responses: dict[str, dict[str, Any]] | None = None,
    default: dict[str, Any] | None = None,
    graders: dict[str, dict[str, Any]] | None = None,
    default_grader: dict[str, Any] | None = None,
    feedback: dict[str, Any] | None = None,
    default_feedback: dict[str, Any] | None = None,
) -> Path:
    path.write_text(
        json.dumps(
            _fake_responses_document(
                responses,
                default,
                graders,
                default_grader,
                feedback,
                default_feedback,
            )
        ),
        encoding="utf-8",
    )
    return path


def _loaded_response(
    skill_call_stdout: Callable[..., str],
    text_stdout: Callable[..., str],
    output: str = "Done.\n",
) -> dict[str, Any]:
    return {
        "stdout": text_stdout(output) + skill_call_stdout("my-skill"),
        "exit": 0,
    }


def _run_error_event(message: str = "evaluation failed") -> str:
    return json.dumps(
        {
            "type": "error",
            "timestamp": 1,
            "sessionID": "ses_evaluation",
            "error": {"type": "unknown", "message": message},
        }
    )


class EvalArtifacts:
    """Read-only access to run, capture, and timeline artifacts."""

    def __init__(self, run_root: Path, capture_dir: Path, timeline_path: Path) -> None:
        self._run_root = run_root
        self._capture_dir = capture_dir
        self._timeline_path = timeline_path

    def run_directories(self) -> list[Path]:
        return sorted(path for path in self._run_root.iterdir() if path.is_dir())

    def case_directories(self) -> list[Path]:
        return sorted(
            case
            for run in self.run_directories()
            for case in run.iterdir()
            if case.is_dir() and not case.name.startswith(".")
        )

    def case_directory(self, identifier: str = "summarize-invoice") -> Path:
        case = self.run_directories()[0] / identifier
        assert case.is_dir(), f"missing case directory {case}"
        return case

    def workspace(self, identifier: str = "summarize-invoice") -> Path:
        return self.case_directory(identifier) / "workspace"

    def original_workspace(self, identifier: str = "summarize-invoice") -> Path:
        return self.case_directory(identifier) / "original"

    def invocation(self, identifier: str = "summarize-invoice") -> dict[str, Any]:
        return json.loads(
            (self._capture_dir / f"{identifier}.json").read_text(encoding="utf-8")
        )

    def stdin(self, identifier: str = "summarize-invoice") -> str:
        return (self._capture_dir / f"{identifier}.stdin.txt").read_text(
            encoding="utf-8"
        )

    def calls(self) -> list[dict[str, Any]]:
        path = self._capture_dir / "calls.jsonl"
        if not path.is_file():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def calls_for(self, role: str) -> list[dict[str, Any]]:
        return [call for call in self.calls() if call["role"] == role]

    def timeline(self) -> list[dict[str, Any]]:
        return [
            json.loads(line)
            for line in self._timeline_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def grader_invocation(
        self, identifier: str = "summarize-invoice"
    ) -> dict[str, Any]:
        return json.loads(
            (self._capture_dir / f"{identifier}.grader.json").read_text(
                encoding="utf-8"
            )
        )

    def grader_stdin(self, identifier: str = "summarize-invoice") -> str:
        return (self._capture_dir / f"{identifier}.grader.stdin.txt").read_text(
            encoding="utf-8"
        )

    def grade_template(self, identifier: str = "summarize-invoice") -> dict[str, Any]:
        return json.loads(
            (self._capture_dir / f"{identifier}.grade-template.json").read_text(
                encoding="utf-8"
            )
        )

    def feedback_invocation(self) -> dict[str, Any]:
        return json.loads(
            (self._capture_dir / "feedback.json").read_text(encoding="utf-8")
        )

    def feedback_stdin(self) -> str:
        return (self._capture_dir / "feedback.stdin.txt").read_text(encoding="utf-8")


@pytest.fixture
def temp_dir(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def repo_dir(temp_dir: Path) -> Path:
    return temp_dir / "repo"


@pytest.fixture
def skill_dir(repo_dir: Path) -> Path:
    skill = repo_dir / "src" / "my-skill"
    (skill / "tests").mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: my-skill\ndescription: Summarize invoices.\n---\n",
        encoding="utf-8",
    )
    (skill / "SPEC.md").write_text(
        "# my-skill\n\n## Trigger\n\n**Fire when:**\n"
        "- the user asks for an invoice summary\n\n"
        "**Do not fire when:**\n- the user asks to pay an invoice\n\n"
        "## Job\n\nProduce a summary with the total.\n\n"
        "## Non-goals\n\n- Paying invoices.\n",
        encoding="utf-8",
    )
    return skill


@pytest.fixture
def run_root_dir(temp_dir: Path) -> Path:
    path = temp_dir / "tmp"
    path.mkdir()
    return path


@pytest.fixture
def opencode_marker(temp_dir: Path) -> Path:
    return temp_dir / "opencode-was-launched"


@pytest.fixture
def fake_responses_path(temp_dir: Path) -> Path:
    path = temp_dir / "fake-opencode-responses.json"
    _write_fake_responses(path)
    return path


@pytest.fixture
def capture_dir(temp_dir: Path) -> Path:
    return temp_dir / "capture"


@pytest.fixture
def timeline_path(temp_dir: Path) -> Path:
    return temp_dir / "timeline.jsonl"


@pytest.fixture
def fake_opencode_env(
    temp_dir: Path,
    run_root_dir: Path,
    opencode_marker: Path,
    fake_responses_path: Path,
    capture_dir: Path,
    timeline_path: Path,
) -> dict[str, str]:
    env = _install_fake_opencode(temp_dir)
    env["SKILL_EVALUATION_RUN_ROOT"] = str(run_root_dir)
    env["FAKE_OPENCODE_MARKER"] = str(opencode_marker)
    env["FAKE_OPENCODE_SPEC"] = str(fake_responses_path)
    env["FAKE_OPENCODE_CAPTURE_DIR"] = str(capture_dir)
    env["FAKE_OPENCODE_TIMELINE"] = str(timeline_path)
    return env


@pytest.fixture
def skill_call_stdout() -> Callable[..., str]:
    return _skill_call_stdout


@pytest.fixture
def text_stdout() -> Callable[..., str]:
    return _text_stdout


@pytest.fixture
def max_concurrency() -> Callable[[list[dict[str, Any]]], int]:
    return _max_concurrency


@pytest.fixture
def default_feedback_text() -> str:
    return DEFAULT_FEEDBACK_TEXT


@pytest.fixture
def write_case(skill_dir: Path) -> Callable[..., Path]:
    def write(
        identifier: str = "summarize-invoice",
        *,
        prompt: str = "Summarize the invoice in input.txt.",
        files: str | dict[str, Any] | list[Any] | None = None,
        assertions: str | dict[str, Any] | list[Any] | None = None,
        root: Path | None = None,
    ) -> Path:
        return _write_case(
            skill_dir,
            identifier,
            prompt=prompt,
            files=files,
            assertions=assertions,
            root=root,
        )

    return write


@pytest.fixture
def write_cases(write_case: Callable[..., Path]) -> Callable[..., None]:
    def write(*identifiers: str) -> None:
        for identifier in identifiers:
            write_case(identifier, prompt=f"Summarize {identifier}.")

    return write


@pytest.fixture
def write_fixture() -> Callable[..., Path]:
    return _write_fixture


@pytest.fixture
def write_fake_responses(fake_responses_path: Path) -> Callable[..., Path]:
    def write(
        responses: dict[str, dict[str, Any]] | None = None,
        default: dict[str, Any] | None = None,
        graders: dict[str, dict[str, Any]] | None = None,
        default_grader: dict[str, Any] | None = None,
        feedback: dict[str, Any] | None = None,
        default_feedback: dict[str, Any] | None = None,
    ) -> Path:
        return _write_fake_responses(
            fake_responses_path,
            responses,
            default,
            graders,
            default_grader,
            feedback,
            default_feedback,
        )

    return write


@pytest.fixture
def loaded_response(
    skill_call_stdout: Callable[..., str],
    text_stdout: Callable[..., str],
) -> Callable[..., dict[str, Any]]:
    def loaded(output: str = "Done.\n") -> dict[str, Any]:
        return _loaded_response(skill_call_stdout, text_stdout, output)

    return loaded


@pytest.fixture
def run_error_event() -> Callable[..., str]:
    return _run_error_event


@pytest.fixture
def concurrent_response(
    loaded_response: Callable[..., dict[str, Any]],
) -> Callable[..., dict[str, Any]]:
    def build(output: str = "Done.\n", stderr: str = "") -> dict[str, Any]:
        return {
            **loaded_response(output),
            "stderr": stderr,
            "barrier": {"name": "target-overlap", "count": 2, "timeout": 10},
            "sleep": 0.1,
        }

    return build


@pytest.fixture
def run_cli(
    temp_dir: Path, fake_opencode_env: dict[str, str]
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(
        *arguments: str | Path,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return _run_cli(
            *arguments,
            cwd=temp_dir,
            env=env or fake_opencode_env,
            timeout=timeout,
        )

    return run


@pytest.fixture
def run_installed_cli(
    temp_dir: Path,
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(
        *arguments: str | Path,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return _run_installed_cli(
            *arguments,
            cwd=cwd or temp_dir,
            env=env,
            timeout=timeout,
        )

    return run


@pytest.fixture
def evaluate(
    skill_dir: Path, run_cli: Callable[..., subprocess.CompletedProcess[str]]
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(
        *arguments: str | Path,
        timeout: float | None = None,
        keep: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """Run evaluate, keeping artifacts by default for inspection."""
        options = (
            (skill_dir, "--model", "test/model", "--keep", *arguments)
            if keep
            else (skill_dir, "--model", "test/model", *arguments)
        )
        return run_cli("evaluate", *options, timeout=timeout)

    return run


@pytest.fixture
def artifacts(
    run_root_dir: Path, capture_dir: Path, timeline_path: Path
) -> EvalArtifacts:
    return EvalArtifacts(run_root_dir, capture_dir, timeline_path)


@pytest.fixture
def output_eval_script() -> Path:
    return SCRIPT


@pytest.fixture
def write_raw() -> Callable[..., None]:
    return _write_raw


@pytest.fixture
def validate_cli(
    temp_dir: Path,
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(
        *arguments: str | Path,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return _run_cli(*arguments, cwd=cwd or temp_dir, env=env)

    return run


@pytest.fixture
def assert_rejected(
    skill_dir: Path,
    validate_cli: Callable[..., subprocess.CompletedProcess[str]],
) -> Callable[..., None]:
    def check(
        *message_parts: str,
        skill: Path | None = None,
        cases: Path | str | None = None,
        cwd: Path | None = None,
    ) -> None:
        arguments: list[str | Path] = ["validate", skill or skill_dir]
        if cases is not None:
            arguments.extend(("--cases", cases))
        result = validate_cli(*arguments, cwd=cwd)
        assert result.returncode == 2, result.stdout
        for part in message_parts:
            assert part in result.stderr

    return check


@pytest.fixture
def assert_fixture_rejected(
    assert_rejected: Callable[..., None],
    write_case: Callable[..., Path],
) -> Callable[..., None]:
    def check(files: str | dict[str, Any] | list[Any], *message_parts: str) -> None:
        write_case(files=files)
        assert_rejected(*message_parts)

    return check


@pytest.fixture
def assert_assertions_rejected(
    assert_rejected: Callable[..., None],
    write_case: Callable[..., Path],
) -> Callable[..., None]:
    def check(
        assertions: str | dict[str, Any] | list[Any], *message_parts: str
    ) -> None:
        write_case(assertions=assertions)
        assert_rejected(*message_parts)

    return check


@pytest.fixture
def layout_run_root(temp_dir: Path) -> Path:
    return temp_dir / "run-abc"


@pytest.fixture
def run_layout(layout_run_root: Path) -> RunLayout:
    return RunLayout(layout_run_root, "my-skill")


@pytest.fixture
def planned_repeat() -> Callable[..., PlannedRepeat]:
    return _planned_repeat


@pytest.fixture
def layout_case_directory(
    layout_run_root: Path,
) -> Callable[..., Path]:
    def create(case_id: str = "summarize-invoice") -> Path:
        case = layout_run_root / case_id
        case.mkdir(parents=True, exist_ok=True)
        return case

    return create


@pytest.fixture
def layout_fixtures_directory(temp_dir: Path) -> Callable[..., Path]:
    def create(case_id: str = "summarize-invoice") -> Path:
        directory = temp_dir / "source-case" / case_id / "files"
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    return create


@pytest.fixture
def layout_skill(temp_dir: Path) -> Path:
    skill = temp_dir / "my-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("manifest\n", encoding="utf-8")
    return skill


@pytest.fixture
def layout_workspace_case(
    layout_run_root: Path,
    run_layout: RunLayout,
    planned_repeat: Callable[..., PlannedRepeat],
) -> CaseLayout:
    layout_run_root.mkdir()
    case = run_layout.case(planned_repeat())
    case.create_case_directory()
    case.create_workspace()
    return case


@pytest.fixture
def assert_skill_staging_rejected(
    layout_workspace_case: CaseLayout,
    run_layout: RunLayout,
) -> Callable[..., None]:
    def check(skill: Path, destination: str, message: str) -> None:
        with pytest.raises(StagingError) as raised:
            if destination == "workspace":
                layout_workspace_case.stage_skill_resources(skill)
            else:
                run_layout.stage_harness_skill_resources(skill)
        assert str(raised.value) == message

    return check
