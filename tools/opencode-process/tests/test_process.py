"""Direct tests at the OpenCode process run and read_version seams."""

from __future__ import annotations

import json
import os
import shutil
import signal
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from opencode_process import OpenCodeError, Termination, read_version, run
from support import install_fake_opencode


class OpenCodeProcessTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.env = install_fake_opencode(self.temp)
        self.work = self.temp / "work"
        self.work.mkdir()

    def use_environment(self, **overrides: str) -> None:
        self.env.update(overrides)
        patcher = mock.patch.dict(os.environ, self.env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def capture(self) -> dict[str, Any]:
        return json.loads((self.temp / "capture.json").read_text(encoding="utf-8"))


class RunTest(OpenCodeProcessTestCase):
    def test_run_passes_fixed_flags_and_captures_streams_and_status(self) -> None:
        self.use_environment(
            FAKE_OPENCODE_STDOUT="hello\n",
            FAKE_OPENCODE_STDERR="noise\n",
            FAKE_OPENCODE_EXIT="3",
        )

        result = run(
            self.work,
            "test-agent",
            "test/model",
            "do the thing\n",
        )

        self.assertEqual(
            self.capture()["arguments"],
            [
                "run",
                "--format",
                "json",
                "--agent",
                "test-agent",
                "--model",
                "test/model",
                "--archived",
            ],
        )
        self.assertEqual(self.capture()["stdin"], "do the thing\n")
        self.assertEqual(self.capture()["cwd"], str(self.work))
        self.assertEqual(self.capture()["pwd"], str(self.work))
        self.assertTrue(self.capture()["new_session"])
        self.assertEqual(result.stdout, "hello\n")
        self.assertEqual(result.stderr, "noise\n")
        self.assertEqual(result.returncode, 3)
        self.assertIsNone(result.termination)
        self.assertFalse(result.timed_out)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_run_passes_standalone_when_requested(self) -> None:
        self.use_environment()

        result = run(
            self.work,
            "test-agent",
            "test/model",
            "prompt",
            standalone=True,
        )

        self.assertEqual(self.capture()["arguments"][-1], "--standalone")
        self.assertEqual(len(self.capture()["arguments"]), 9)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.timed_out)

    def test_timeout_signals_the_process_group_with_sigterm(self) -> None:
        self.use_environment(FAKE_OPENCODE_SLEEP="30")

        started = time.monotonic()
        result = run(
            self.work,
            "test-agent",
            "test/model",
            "prompt",
            timeout=0.2,
        )
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        self.assertEqual(result.termination, Termination.SIGTERM)
        self.assertLess(elapsed, 0.9)

    def test_ignored_sigterm_escalates_to_sigkill(self) -> None:
        marker = self.temp / "sigterm-received"
        self.use_environment(
            FAKE_OPENCODE_SLEEP="30",
            FAKE_OPENCODE_IGNORE_SIGTERM="1",
            FAKE_OPENCODE_SIGTERM_MARKER=str(marker),
        )

        started = time.monotonic()
        result = run(
            self.work,
            "test-agent",
            "test/model",
            "prompt",
            timeout=0.2,
        )
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        self.assertEqual(result.termination, Termination.SIGKILL)
        self.assertTrue(marker.is_file(), "SIGTERM was not delivered")
        self.assertGreaterEqual(elapsed, 1.1)
        self.assertLess(elapsed, 4)

    def test_escaped_descendant_holding_pipes_does_not_hang_the_run(self) -> None:
        descendant_marker = self.temp / "descendant-pid"
        self.use_environment(
            FAKE_OPENCODE_SLEEP="30",
            FAKE_OPENCODE_IGNORE_SIGTERM="1",
            FAKE_OPENCODE_SPAWN_DESCENDANT="1",
            FAKE_OPENCODE_DESCENDANT_PID=str(descendant_marker),
        )

        started = time.monotonic()
        try:
            result = run(
                self.work,
                "test-agent",
                "test/model",
                "prompt",
                timeout=0.2,
            )
        finally:
            if descendant_marker.is_file():
                descendant = int(descendant_marker.read_text(encoding="utf-8"))
                try:
                    os.kill(descendant, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        self.assertEqual(result.termination, Termination.SIGKILL)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertLess(elapsed, 5)

    def test_run_raises_when_opencode_cannot_be_launched(self) -> None:
        empty = self.temp / "empty"
        empty.mkdir()
        self.use_environment(PATH=str(empty))

        with self.assertRaises(OpenCodeError) as caught:
            run(self.work, "agent", "model", "prompt")

        self.assertIn(str(self.work), str(caught.exception))


class ReadVersionTest(OpenCodeProcessTestCase):
    def test_read_version_prefers_trimmed_stdout(self) -> None:
        self.use_environment(
            FAKE_OPENCODE_VERSION_STDOUT="  fake-opencode 1.2.3\n",
            FAKE_OPENCODE_VERSION_STDERR="stderr noise\n",
        )

        self.assertEqual(read_version(), "fake-opencode 1.2.3")

    def test_read_version_falls_back_to_trimmed_stderr(self) -> None:
        self.use_environment(
            FAKE_OPENCODE_VERSION_STDOUT="  \n",
            FAKE_OPENCODE_VERSION_STDERR="  fallback 4.5.6\n",
        )

        self.assertEqual(read_version(), "fallback 4.5.6")

    def test_read_version_rejects_nonzero_exit(self) -> None:
        self.use_environment(
            FAKE_OPENCODE_VERSION_STDERR="unsupported environment\n",
            FAKE_OPENCODE_VERSION_EXIT="7",
        )

        with self.assertRaises(OpenCodeError) as caught:
            read_version()

        self.assertIn("7", str(caught.exception))
        self.assertIn("unsupported environment", str(caught.exception))

    def test_read_version_rejects_empty_output(self) -> None:
        self.use_environment(
            FAKE_OPENCODE_VERSION_STDOUT=" \n",
            FAKE_OPENCODE_VERSION_STDERR="\n",
        )

        with self.assertRaises(OpenCodeError):
            read_version()

    def test_read_version_rejects_missing_executable(self) -> None:
        empty = self.temp / "empty"
        empty.mkdir()
        self.use_environment(PATH=str(empty))

        with self.assertRaises(OpenCodeError):
            read_version()


if __name__ == "__main__":
    unittest.main()
