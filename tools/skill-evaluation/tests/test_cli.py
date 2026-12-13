"""Smoke tests for the installed console script."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from support import SCRIPT, run_installed_cli


class CliSmokeTest(unittest.TestCase):
    def test_help_runs_from_outside_the_project(self) -> None:
        self.assertTrue(SCRIPT.is_file(), "missing console script")

        with tempfile.TemporaryDirectory() as directory:
            result = run_installed_cli("--help", cwd=Path(directory))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: skill-evaluation", result.stdout)
        self.assertIn("validate", result.stdout)

    def test_validate_help_documents_the_skill_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_installed_cli("validate", "--help", cwd=Path(directory))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage: skill-evaluation validate", result.stdout)
        self.assertIn("skill-dir", result.stdout)
        self.assertIn("--cases", result.stdout)

    def test_missing_subcommand_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_installed_cli(cwd=Path(directory))

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("usage: skill-evaluation", result.stderr)

    def test_missing_skill_directory_argument_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_installed_cli("validate", cwd=Path(directory))

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("skill-dir", result.stderr)

    def test_extra_argument_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_installed_cli("validate", "one", "two", cwd=Path(directory))

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("unrecognized arguments", result.stderr)

    def test_unknown_subcommand_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = run_installed_cli("frobnicate", "skill", cwd=Path(directory))

        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("invalid choice", result.stderr)
