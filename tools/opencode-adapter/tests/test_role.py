"""Direct public-interface tests for OpenCode adapter role preparation and runs."""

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

from opencode_adapter import (
    OpenCodeError,
    PermissionProfile,
    Role,
    RoleRun,
    Termination,
    TimeoutObservation,
    format_timeout,
    prepare_role,
    run_role,
)
from opencode_adapter_support import install_fake_opencode


class RoleAdapterTestCase(unittest.TestCase):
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

    def profile(self, directory: Path | None = None) -> PermissionProfile:
        profile = PermissionProfile(directory or self.work)
        profile.allow_directory("read", ".")
        profile.allow_file("edit", "output.md")
        return profile


class PrepareRoleTest(RoleAdapterTestCase):
    def test_prepare_role_writes_agent_config_and_returns_prepared_role(self) -> None:
        role = prepare_role(
            "test-role",
            "Isolated test role.",
            self.work,
            self.profile(),
        )

        self.assertRegex(role.agent_name, r"^test-role-[0-9a-f]{32}$")
        self.assertEqual(role.working_directory, self.work)
        config_path = self.work / ".opencode" / "opencode.json"
        document = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(document["$schema"], "https://opencode.ai/config.json")
        self.assertEqual(list(document["agents"]), [role.agent_name])
        definition = document["agents"][role.agent_name]
        self.assertEqual(definition["description"], "Isolated test role.")
        self.assertEqual(definition["mode"], "all")
        self.assertEqual(
            definition["permissions"],
            [
                {"action": "*", "resource": "*", "effect": "deny"},
                {"action": "read", "resource": "*", "effect": "allow"},
                {"action": "read", "resource": f"{self.work}/*", "effect": "allow"},
                {"action": "edit", "resource": "output.md", "effect": "allow"},
                {
                    "action": "edit",
                    "resource": f"{self.work}/output.md",
                    "effect": "allow",
                },
            ],
        )

    def test_agent_names_use_declared_prefix_and_are_unique(self) -> None:
        first_directory = self.temp / "first"
        second_directory = self.temp / "second"
        first_directory.mkdir()
        second_directory.mkdir()

        first = prepare_role(
            "custom-prefix",
            "First role.",
            first_directory,
            self.profile(first_directory),
        )
        second = prepare_role(
            "custom-prefix",
            "Second role.",
            second_directory,
            self.profile(second_directory),
        )

        self.assertTrue(first.agent_name.startswith("custom-prefix-"))
        self.assertTrue(second.agent_name.startswith("custom-prefix-"))
        self.assertNotEqual(first.agent_name, second.agent_name)

    def test_prepare_role_rejects_empty_prefix(self) -> None:
        with self.assertRaises(ValueError):
            prepare_role(
                "",
                "Unnamed role.",
                self.work,
                self.profile(),
            )

    def test_prepare_role_raises_adapter_error_when_config_cannot_be_written(
        self,
    ) -> None:
        (self.work / ".opencode").write_text("not a directory", encoding="utf-8")

        with self.assertRaises(OpenCodeError) as caught:
            prepare_role(
                "test-role",
                "Blocked role.",
                self.work,
                self.profile(),
            )

        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertIn(str(self.work), str(caught.exception))


class RunRoleTest(RoleAdapterTestCase):
    def prepared_role(self) -> Role:
        return prepare_role(
            "test-role",
            "Isolated test role.",
            self.work,
            self.profile(),
        )

    def test_run_role_passes_role_arguments_and_captures_outcome(self) -> None:
        self.use_environment(
            FAKE_OPENCODE_STDOUT="hello\n",
            FAKE_OPENCODE_STDERR="noise\n",
            FAKE_OPENCODE_EXIT="3",
        )
        role = self.prepared_role()
        files_before = sorted(
            path.relative_to(self.work) for path in self.work.rglob("*")
        )

        result = run_role(role, "do the thing\n", "test/model", timeout=12)

        capture = self.capture()
        self.assertEqual(
            capture["arguments"],
            [
                "run",
                "--format",
                "json",
                "--agent",
                role.agent_name,
                "--model",
                "test/model",
                "--archived",
            ],
        )
        self.assertEqual(capture["stdin"], "do the thing\n")
        self.assertEqual(capture["cwd"], str(self.work))
        self.assertEqual(capture["pwd"], str(self.work))
        self.assertTrue(capture["new_session"])
        self.assertIsInstance(result, RoleRun)
        self.assertEqual(result.stdout, "hello\n")
        self.assertEqual(result.stderr, "noise\n")
        self.assertEqual(result.returncode, 3)
        self.assertIsNone(result.timeout)
        self.assertFalse(result.timed_out)
        self.assertEqual(
            sorted(path.relative_to(self.work) for path in self.work.rglob("*")),
            files_before,
        )

    def test_run_role_passes_standalone_when_requested(self) -> None:
        self.use_environment()
        role = self.prepared_role()

        result = run_role(role, "prompt", "test/model", standalone=True)

        self.assertEqual(self.capture()["arguments"][-1], "--standalone")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.timed_out)
        self.assertIsNone(result.timeout)

    def test_run_role_raises_adapter_error_when_opencode_cannot_be_launched(
        self,
    ) -> None:
        empty = self.temp / "empty"
        empty.mkdir()
        self.use_environment(PATH=str(empty))
        role = self.prepared_role()

        with self.assertRaises(OpenCodeError) as caught:
            run_role(role, "prompt", "model")

        self.assertIn(str(self.work), str(caught.exception))

    def test_timeout_returns_sigterm_outcome_with_limit_and_message(self) -> None:
        self.use_environment(FAKE_OPENCODE_SLEEP="30")
        role = self.prepared_role()

        started = time.monotonic()
        result = run_role(role, "prompt", "test/model", timeout=0.2)
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        expected = TimeoutObservation(
            limit=0.2,
            termination=Termination.SIGTERM,
        )
        self.assertEqual(result.timeout, expected)
        self.assertEqual(
            format_timeout(expected, "probe"),
            "probe timed out after 0.2s; sent SIGTERM",
        )
        self.assertLess(elapsed, 0.9)

    def test_ignored_sigterm_escalates_to_sigkill_with_escalation_detail(
        self,
    ) -> None:
        marker = self.temp / "sigterm-received"
        self.use_environment(
            FAKE_OPENCODE_SLEEP="30",
            FAKE_OPENCODE_IGNORE_SIGTERM="1",
            FAKE_OPENCODE_SIGTERM_MARKER=str(marker),
        )
        role = self.prepared_role()

        started = time.monotonic()
        result = run_role(role, "prompt", "test/model", timeout=0.2)
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        expected = TimeoutObservation(
            limit=0.2,
            termination=Termination.SIGKILL,
        )
        self.assertEqual(result.timeout, expected)
        self.assertTrue(marker.is_file(), "SIGTERM was not delivered")
        self.assertEqual(
            format_timeout(expected, "feedback role"),
            "feedback role timed out after 0.2s; sent SIGTERM, then SIGKILL",
        )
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
        role = self.prepared_role()

        started = time.monotonic()
        try:
            result = run_role(role, "prompt", "test/model", timeout=0.2)
        finally:
            if descendant_marker.is_file():
                descendant = int(descendant_marker.read_text(encoding="utf-8"))
                try:
                    os.kill(descendant, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        elapsed = time.monotonic() - started

        self.assertTrue(result.timed_out)
        self.assertEqual(
            result.timeout,
            TimeoutObservation(limit=0.2, termination=Termination.SIGKILL),
        )
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertLess(elapsed, 5)


class TimeoutFormattingTest(unittest.TestCase):
    def test_formats_whole_second_limit_without_decimal(self) -> None:
        timeout = TimeoutObservation(
            limit=300,
            termination=Termination.SIGTERM,
        )

        self.assertEqual(
            format_timeout(timeout, "target"),
            "target timed out after 300s; sent SIGTERM",
        )

    def test_formats_decimal_limit_and_sigkill_escalation(self) -> None:
        timeout = TimeoutObservation(
            limit=0.25,
            termination=Termination.SIGKILL,
        )

        self.assertEqual(
            format_timeout(timeout, "grader"),
            "grader timed out after 0.25s; sent SIGTERM, then SIGKILL",
        )

    def test_timed_out_cannot_be_set_independently_on_records(self) -> None:
        kwargs: Any = {
            "returncode": 0,
            "stdout": "",
            "stderr": "",
            "timed_out": True,
        }
        with self.assertRaises(TypeError):
            RoleRun(**kwargs)


if __name__ == "__main__":
    unittest.main()
