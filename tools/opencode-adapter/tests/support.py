"""Shared helpers for direct OpenCode adapter tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path

FAKE_OPENCODE_SCRIPT = """\
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


arguments = sys.argv[1:]
if arguments == ["--version"]:
    sys.stdout.write(os.environ.get("FAKE_OPENCODE_VERSION_STDOUT", ""))
    sys.stderr.write(os.environ.get("FAKE_OPENCODE_VERSION_STDERR", ""))
    raise SystemExit(int(os.environ.get("FAKE_OPENCODE_VERSION_EXIT", "0")))

prompt = sys.stdin.read()
capture_path = os.environ.get("FAKE_OPENCODE_CAPTURE")
if capture_path:
    Path(capture_path).write_text(
        json.dumps(
            {
                "arguments": arguments,
                "cwd": os.getcwd(),
                "pwd": os.environ.get("PWD"),
                "stdin": prompt,
                "pid": os.getpid(),
                "new_session": (
                    os.getpid() == os.getsid(0) == os.getpgrp()
                ),
            }
        ),
        encoding="utf-8",
    )

if os.environ.get("FAKE_OPENCODE_IGNORE_SIGTERM") == "1":
    def handle_sigterm(signum, frame):
        marker = os.environ.get("FAKE_OPENCODE_SIGTERM_MARKER")
        if marker:
            Path(marker).write_text("SIGTERM\\n", encoding="utf-8")

    signal.signal(signal.SIGTERM, handle_sigterm)

if os.environ.get("FAKE_OPENCODE_SPAWN_DESCENDANT") == "1":
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.DEVNULL,
        stdout=sys.stdout,
        stderr=sys.stderr,
        start_new_session=True,
        close_fds=True,
    )
    marker = os.environ.get("FAKE_OPENCODE_DESCENDANT_PID")
    if marker:
        Path(marker).write_text(str(child.pid), encoding="utf-8")

sys.stdout.write(os.environ.get("FAKE_OPENCODE_STDOUT", ""))
sys.stderr.write(os.environ.get("FAKE_OPENCODE_STDERR", ""))
sys.stdout.flush()
sys.stderr.flush()

sleep = os.environ.get("FAKE_OPENCODE_SLEEP")
if sleep:
    time.sleep(float(sleep))
raise SystemExit(int(os.environ.get("FAKE_OPENCODE_EXIT", "0")))
"""


def install_fake_opencode(directory: Path) -> dict[str, str]:
    """Put a minimal fake OpenCode executable first on PATH."""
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
        "FAKE_OPENCODE_CAPTURE": str(directory / "capture.json"),
    }
