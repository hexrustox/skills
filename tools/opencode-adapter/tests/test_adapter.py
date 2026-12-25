"""Direct tests at the OpenCode adapter public interface and read_version seam."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import opencode_adapter
from opencode_adapter import OpenCodeError, read_version
from opencode_adapter_support import install_fake_opencode


class PublicInterfaceTest(unittest.TestCase):
    def test_raw_launch_and_config_writing_entry_points_are_retired(self) -> None:
        for retired in ("run", "write_agent_config"):
            with self.subTest(retired=retired):
                self.assertFalse(hasattr(opencode_adapter, retired))
                self.assertNotIn(retired, opencode_adapter.__all__)

    def test_transcript_facts_entry_points_are_retired(self) -> None:
        for retired in ("TranscriptFacts", "read_transcript"):
            with self.subTest(retired=retired):
                self.assertFalse(hasattr(opencode_adapter, retired))
                self.assertNotIn(retired, opencode_adapter.__all__)

    def test_processrun_record_is_retired(self) -> None:
        self.assertFalse(hasattr(opencode_adapter, "ProcessRun"))
        self.assertNotIn("ProcessRun", opencode_adapter.__all__)

    def test_version_outcome_and_permission_interfaces_remain_public(
        self,
    ) -> None:
        for public in (
            "OpenCodeError",
            "OpenCodeRunOutcome",
            "OtherSkillCall",
            "PermissionProfile",
            "Role",
            "RoleRun",
            "TargetCallResult",
            "Termination",
            "TimeoutObservation",
            "format_timeout",
            "interpret_run",
            "prepare_role",
            "read_version",
            "run_role",
        ):
            with self.subTest(public=public):
                self.assertTrue(hasattr(opencode_adapter, public))
                self.assertIn(public, opencode_adapter.__all__)


class OpenCodeAdapterTestCase(unittest.TestCase):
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


class ReadVersionTest(OpenCodeAdapterTestCase):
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
