"""Shared fixtures and builders for description-trigger tests."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from description_trigger.cli import main
from opencode_adapter import read_version as _read_opencode_version
from skill_repeats import PlannedRepeat, plan_repeats

JsonPayload = str | dict[str, Any] | list[Any]
Response = dict[str, Any] | list[dict[str, Any]]

SCRIPT = Path(sys.executable).with_name("description-trigger")

_opencode_versions: dict[str, str] = {}


def _cached_opencode_version() -> str:
    """Read the OpenCode version once per fake version instead of once per evaluate."""
    key = os.environ.get("FAKE_OPENCODE_VERSION", "")
    if key not in _opencode_versions:
        _opencode_versions[key] = _read_opencode_version()
    return _opencode_versions[key]


FAKE_OPENCODE_SCRIPT = """\
import fcntl
import hashlib
import json
import os
import signal
import sys
import time
from pathlib import Path


def log_event(event: str) -> None:
    path = os.environ.get("FAKE_OPENCODE_EVENT_LOG")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({"event": event, "time": time.time(), "pid": os.getpid()})
            + "\\n"
        )


def wait_for_peers() -> None:
    directory_path = os.environ.get("FAKE_OPENCODE_PEER_DIR")
    if not directory_path:
        return
    expected = int(os.environ.get("FAKE_OPENCODE_EXPECT_PEERS", "1"))
    directory = Path(directory_path)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{os.getpid()}.peer").touch()
    deadline = time.monotonic() + 5
    while len(list(directory.iterdir())) < expected and time.monotonic() < deadline:
        time.sleep(0.01)


def next_response_index(key: str) -> int:
    state_directory = os.environ.get("FAKE_OPENCODE_STATE")
    if not state_directory:
        return 0
    directory = Path(state_directory)
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    counter_path = directory / f"{digest}.count"
    with open(counter_path, "a+", encoding="utf-8") as counter:
        fcntl.flock(counter, fcntl.LOCK_EX)
        counter.seek(0)
        raw = counter.read().strip()
        index = int(raw) if raw else 0
        counter.seek(0)
        counter.truncate()
        counter.write(str(index + 1))
        counter.flush()
    return index


def skill_call(skill_id: str) -> str:
    event = {
        "type": "tool_use",
        "timestamp": 1,
        "sessionID": "ses_probe",
        "part": {
            "partID": "prt_probe",
            "sessionID": "ses_probe",
            "messageID": "msg_probe",
            "type": "tool",
            "id": "tool_probe",
            "tool": "skill",
            "state": {
                "status": "completed",
                "input": {"id": skill_id},
                "output": "loaded",
                "title": "skill",
                "metadata": {},
                "time": {"start": 0, "end": 1},
            },
        },
    }
    return json.dumps(event) + "\\n"


def verify_probe(arguments: list[str], response: dict) -> str:
    cwd = Path.cwd()
    agent = arguments[arguments.index("--agent") + 1]
    config_path = cwd / ".opencode" / "opencode.json"
    assert config_path.is_file()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    definition = config["agents"][agent]
    assert definition["mode"] == "all"
    skills = cwd / ".opencode" / "skills"
    skill_directories = sorted(path.name for path in skills.iterdir() if path.is_dir())
    expected = response.get("expected_skills")
    if expected is not None:
        assert skill_directories == sorted(expected), (
            f"unexpected probe skills: {skill_directories} != {sorted(expected)}"
        )
    target = response.get("target")
    if target is None:
        assert len(skill_directories) == 1, skill_directories
        target = skill_directories[0]
    assert target in skill_directories, (target, skill_directories)
    for name in skill_directories:
        assert (skills / name / "SKILL.md").is_file(), name
    permissions = definition["permissions"]
    assert permissions[0] == {"action": "*", "resource": "*", "effect": "deny"}
    allowed_skills = sorted(
        rule["resource"]
        for rule in permissions
        if rule["action"] == "skill" and rule["effect"] == "allow"
    )
    assert allowed_skills == skill_directories, (allowed_skills, skill_directories)
    assert all(rule["action"] == "skill" for rule in permissions[1:]), permissions
    return skill_call(target)


arguments = sys.argv[1:]
marker = os.environ.get("FAKE_OPENCODE_MARKER")
if marker:
    Path(marker).touch()
if arguments == ["--version"]:
    print(os.environ.get("FAKE_OPENCODE_VERSION", "fake-opencode 9.9.9"))
    raise SystemExit(0)

log_event("start")
wait_for_peers()
cwd = Path.cwd()
(cwd / "fake-opencode.json").write_text(
    json.dumps(
        {
            "arguments": arguments,
            "cwd": str(cwd),
            "pwd": os.environ.get("PWD"),
            "pid": os.getpid(),
        }
    ),
    encoding="utf-8",
)
prompt = sys.stdin.read()
(cwd / "fake-prompt.txt").write_text(prompt, encoding="utf-8")

spec = {}
spec_path = os.environ.get("FAKE_OPENCODE_SPEC")
if spec_path:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
prompts = spec.get("prompts", {})
if prompt in prompts:
    response = prompts[prompt]
    response_key = prompt
else:
    response = spec.get("default", {})
    response_key = "<default>"
if isinstance(response, list):
    index = next_response_index(response_key)
    response = response[index % len(response)] if response else {}
if response.get("ignore_sigterm"):
    marker = os.environ.get("FAKE_OPENCODE_SIGTERM_MARKER")

    def handle_sigterm(signum, frame):
        if marker:
            Path(marker).touch()

    signal.signal(signal.SIGTERM, handle_sigterm)
if response.get("verify_probe"):
    stdout = verify_probe(arguments, response)
else:
    stdout = response.get("stdout", "")
sys.stdout.write(stdout)
stderr = response.get("stderr", "")
sys.stderr.write(stderr)
sys.stdout.flush()
sys.stderr.flush()
sleep = response.get("sleep")
if sleep:
    time.sleep(float(sleep))
log_event("end")
raise SystemExit(response.get("exit", 0))
"""


def _skill_call_stdout(
    skill_id: str,
    *,
    field: str = "id",
    status: str = "completed",
    additional_input: dict[str, str] | None = None,
) -> str:
    """Build one JSON transcript line for a skill tool call."""
    state: dict[str, Any] = {
        "status": status,
        "input": {field: skill_id, **(additional_input or {})},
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
        "sessionID": "ses_probe",
        "part": {
            "partID": "prt_probe",
            "sessionID": "ses_probe",
            "messageID": "msg_probe",
            "type": "tool",
            "id": "tool_probe",
            "tool": "skill",
            "state": state,
        },
    }
    return json.dumps(event) + "\n"


def _install_fake_opencode(
    directory: Path,
    *,
    version: str = "fake-opencode 9.9.9",
) -> dict[str, str]:
    """Put a model-free OpenCode replacement first on PATH."""
    bin_directory = directory / "bin"
    bin_directory.mkdir()
    executable = bin_directory / "opencode"
    executable.write_text(
        f"#!{sys.executable}\n{FAKE_OPENCODE_SCRIPT}",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return {
        **os.environ,
        "PATH": f"{bin_directory}{os.pathsep}{os.environ.get('PATH', '')}",
        "FAKE_OPENCODE_VERSION": version,
    }


def _run_cli(
    *arguments: str | Path,
    cwd: Path,
    env: dict[str, str] | None = None,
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
) -> subprocess.CompletedProcess[str]:
    """Run the installed console script and capture its output."""
    return subprocess.run(
        [str(SCRIPT), *(str(argument) for argument in arguments)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _valid_cases() -> dict[str, Any]:
    return {
        "competitors": {
            "translate-document": "Translate a document into another language.",
            "diagnose-build-failure": "Diagnose and explain build or CI failures.",
        },
        "cases": {
            "direct-request": {
                "prompt": "Summarize this document for me.",
                "expect": True,
                "available": ["translate-document"],
            },
            "indirect-request": {
                "prompt": "I have a pile of notes and need the key points pulled out.",
                "expect": True,
                "available": ["translate-document"],
            },
            "near-miss-phrasing": {
                "prompt": "Turn these paragraphs into a short overview.",
                "expect": True,
                "available": ["translate-document"],
            },
            "adjacent-task": {
                "prompt": "Translate this document into French.",
                "expect": False,
                "available": ["translate-document"],
            },
            "out-of-scope-keyword": {
                "prompt": "Summarize why the build failed.",
                "expect": False,
                "available": ["diagnose-build-failure"],
            },
            "too-vague": {
                "prompt": "Can you help me with this?",
                "expect": False,
                "available": ["translate-document"],
            },
        },
    }


@pytest.fixture
def repo_dir(tmp_path: Path) -> Path:
    return tmp_path / "repo"


@pytest.fixture
def skill_dir(repo_dir: Path) -> Path:
    return repo_dir / "src" / "my-skill"


@pytest.fixture
def probe_skill(tmp_path: Path) -> Path:
    skill = tmp_path / "my-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("# My Skill\n", encoding="utf-8")
    return skill


@pytest.fixture
def probe_run_root(tmp_path: Path) -> Path:
    return tmp_path / "run"


@pytest.fixture
def probe_directory(probe_run_root: Path) -> Path:
    return probe_run_root / "probe"


@pytest.fixture
def probe_planned() -> PlannedRepeat:
    return plan_repeats(["probe"]).entries[0]


@pytest.fixture
def write_skill(skill_dir: Path) -> Callable[..., Path]:
    def write_skill(
        frontmatter: str | None = None,
        body: str = "# My Skill\n",
        directory: Path | None = None,
    ) -> Path:
        target = directory or skill_dir
        target.mkdir(parents=True, exist_ok=True)
        if frontmatter is None:
            frontmatter = (
                "name: my-skill\n"
                "description: Summarize documents and pull out the key points."
            )
        (target / "SKILL.md").write_text(
            f"---\n{frontmatter}\n---\n{body}",
            encoding="utf-8",
        )
        return target

    return write_skill


@pytest.fixture
def skill(skill_dir: Path, write_skill: Callable[..., Path]) -> Path:
    write_skill()
    return skill_dir


@pytest.fixture
def default_cases(skill_dir: Path) -> Path:
    return skill_dir / "tests" / "description-trigger.json"


@pytest.fixture
def write_cases(default_cases: Path) -> Callable[..., Path]:
    def write_cases(payload: JsonPayload, path: Path | None = None) -> Path:
        target = path or default_cases
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, str):
            target.write_text(payload, encoding="utf-8")
        else:
            target.write_text(json.dumps(payload), encoding="utf-8")
        return target

    return write_cases


@pytest.fixture
def case_file() -> dict[str, Any]:
    return _valid_cases()


@pytest.fixture
def cases(case_file: dict[str, Any]) -> dict[str, Any]:
    return case_file["cases"]


@pytest.fixture
def spec_path(tmp_path: Path) -> Path:
    return tmp_path / "spec.json"


@pytest.fixture
def marker_path(tmp_path: Path) -> Path:
    return tmp_path / "opencode-launched"


@pytest.fixture
def probe_root(tmp_path: Path) -> Path:
    path = tmp_path / "tmp"
    path.mkdir()
    return path


@pytest.fixture
def write_spec(spec_path: Path) -> Callable[..., Path]:
    def write_spec(
        *,
        prompts: dict[str, Response] | None = None,
        default: Response | None = None,
    ) -> Path:
        spec_path.write_text(
            json.dumps({"prompts": prompts or {}, "default": default or {}}),
            encoding="utf-8",
        )
        return spec_path

    return write_spec


@pytest.fixture
def opencode_env(
    tmp_path: Path,
    marker_path: Path,
    spec_path: Path,
    probe_root: Path,
    write_spec: Callable[..., Path],
) -> dict[str, str]:
    write_spec(default={"stdout": "", "exit": 0})
    environment = _install_fake_opencode(tmp_path)
    environment["FAKE_OPENCODE_MARKER"] = str(marker_path)
    environment["FAKE_OPENCODE_SPEC"] = str(spec_path)
    environment["DESCRIPTION_TRIGGER_PROBE_ROOT"] = str(probe_root)
    return environment


@pytest.fixture
def written_cases(
    skill: Path,
    default_cases: Path,
    case_file: dict[str, Any],
    write_cases: Callable[..., Path],
) -> Path:
    write_cases(case_file)
    return default_cases


@pytest.fixture
def skill_call_stdout() -> Callable[..., str]:
    return _skill_call_stdout


@pytest.fixture
def trigger_expected_cases(
    cases: dict[str, Any],
    write_spec: Callable[..., Path],
) -> Callable[..., None]:
    def trigger_expected_cases(*, field: str = "id") -> None:
        write_spec(
            prompts={
                case["prompt"]: {
                    "stdout": _skill_call_stdout("my-skill", field=field),
                }
                for case in cases.values()
                if case["expect"]
            },
            default={"stdout": "", "exit": 0},
        )

    return trigger_expected_cases


@pytest.fixture
def triggering_prompts(
    cases: dict[str, Any],
) -> Callable[[], dict[str, Response]]:
    def triggering_prompts() -> dict[str, Response]:
        return {
            case["prompt"]: {"stdout": _skill_call_stdout("my-skill")}
            for case in cases.values()
            if case["expect"]
        }

    return triggering_prompts


@pytest.fixture
def run_cli(
    tmp_path: Path,
    opencode_env: dict[str, str],
) -> Callable[..., subprocess.CompletedProcess[str]]:
    default_env = opencode_env

    def run_cli(
        *arguments: str | Path,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return _run_cli(*arguments, cwd=tmp_path, env=env or default_env)

    return run_cli


@pytest.fixture
def evaluate(
    run_cli: Callable[..., subprocess.CompletedProcess[str]],
    skill: Path,
    written_cases: Path,
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def evaluate(
        *arguments: str | Path,
    ) -> subprocess.CompletedProcess[str]:
        return run_cli(
            "evaluate",
            skill,
            "--model",
            "test/model",
            *arguments,
        )

    return evaluate


@pytest.fixture
def get_run_directories(probe_root: Path) -> Callable[[], list[Path]]:
    def get_run_directories() -> list[Path]:
        return sorted(path for path in probe_root.iterdir() if path.is_dir())

    return get_run_directories


@pytest.fixture
def probe_directories(
    get_run_directories: Callable[[], list[Path]],
) -> Callable[[], list[Path]]:
    def probe_directories() -> list[Path]:
        return sorted(
            probe
            for run in get_run_directories()
            for probe in run.iterdir()
            if probe.is_dir()
        )

    return probe_directories


@pytest.fixture
def probe_config() -> Callable[[Path], dict[str, Any]]:
    def probe_config(probe: Path) -> dict[str, Any]:
        return json.loads(
            (probe / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )

    return probe_config


@pytest.fixture
def cli_script() -> Path:
    return SCRIPT


@pytest.fixture
def run_installed_cli() -> Callable[..., subprocess.CompletedProcess[str]]:
    return _run_installed_cli
