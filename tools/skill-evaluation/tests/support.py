"""Shared helpers for CLI subprocess tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT = Path(sys.executable).with_name("skill-evaluation")

FAKE_OPENCODE_SCRIPT = """\
import json
import os
import sys
import time
from pathlib import Path


arguments = sys.argv[1:]
marker = os.environ.get("FAKE_OPENCODE_MARKER")
if marker:
    Path(marker).touch()
if arguments == ["--version"]:
    print(os.environ.get("FAKE_OPENCODE_VERSION", "fake-opencode 9.9.9"))
    raise SystemExit(0)

cwd = Path.cwd()
prompt = sys.stdin.read()
capture = Path(os.environ.get("FAKE_OPENCODE_CAPTURE_DIR", cwd))
capture.mkdir(parents=True, exist_ok=True)
case_id = cwd.parent.name if cwd.name == "workspace" else cwd.name
(capture / f"{case_id}.json").write_text(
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
(capture / f"{case_id}.stdin.txt").write_text(prompt, encoding="utf-8")

spec = {}
spec_path = os.environ.get("FAKE_OPENCODE_SPEC")
if spec_path:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
response = spec.get("cases", {}).get(case_id, spec.get("default", {}))
sys.stdout.write(response.get("stdout", ""))
sys.stderr.write(response.get("stderr", ""))
sys.stdout.flush()
sys.stderr.flush()
sleep = response.get("sleep")
if sleep:
    time.sleep(float(sleep))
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


def run_cli(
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


def install_fake_opencode(
    directory: Path,
    *,
    version: str = "fake-opencode 9.9.9",
) -> dict[str, str]:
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
        "FAKE_OPENCODE_VERSION": version,
    }


def fake_opencode_environment(directory: Path) -> tuple[Path, dict[str, str]]:
    """Put an OpenCode replacement on PATH that records any launch."""
    marker = directory / "opencode-was-launched"
    env = install_fake_opencode(directory)
    env["FAKE_OPENCODE_MARKER"] = str(marker)
    return marker, env
