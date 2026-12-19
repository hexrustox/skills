"""Direct tests at the OpenCode adapter permission-profile seam."""

from __future__ import annotations

import unittest
from pathlib import Path

from opencode_adapter import PermissionProfile


class PermissionProfileTest(unittest.TestCase):
    def test_new_profile_starts_with_deny_all(self) -> None:
        profile = PermissionProfile()

        self.assertEqual(
            profile.rules(),
            ({"action": "*", "resource": "*", "effect": "deny"},),
        )

    def test_allow_and_deny_append_rules_in_call_order(self) -> None:
        profile = PermissionProfile()

        profile.allow("read", "*")
        profile.deny("read", "/run/secret")
        profile.allow("read", "/run/case/*")

        self.assertEqual(
            profile.rules(),
            (
                {"action": "*", "resource": "*", "effect": "deny"},
                {"action": "read", "resource": "*", "effect": "allow"},
                {"action": "read", "resource": "/run/secret", "effect": "deny"},
                {"action": "read", "resource": "/run/case/*", "effect": "allow"},
            ),
        )

    def test_path_helpers_emit_relative_then_absolute_base_rules(self) -> None:
        profile = PermissionProfile()

        profile.allow_path("read", Path("/run/case"), ".opencode/skills/*")
        profile.deny_path("edit", "/run/case", "output.md")

        self.assertEqual(
            profile.rules(),
            (
                {"action": "*", "resource": "*", "effect": "deny"},
                {
                    "action": "read",
                    "resource": ".opencode/skills/*",
                    "effect": "allow",
                },
                {
                    "action": "read",
                    "resource": "/run/case/.opencode/skills/*",
                    "effect": "allow",
                },
                {"action": "edit", "resource": "output.md", "effect": "deny"},
                {
                    "action": "edit",
                    "resource": "/run/case/output.md",
                    "effect": "deny",
                },
            ),
        )

    def test_path_helpers_join_base_without_doubling_separator(self) -> None:
        profile = PermissionProfile()

        profile.allow_path("read", "/run/case/", "output.md")

        self.assertEqual(profile.rules()[2]["resource"], "/run/case/output.md")

    def test_rules_returns_an_immutable_snapshot(self) -> None:
        profile = PermissionProfile()
        profile.allow("read", "*")
        expected = profile.rules()

        snapshot = profile.rules()
        snapshot[0]["effect"] = "allow"
        snapshot[0]["resource"] = "/mutated"

        self.assertEqual(profile.rules(), expected)
        self.assertEqual(
            profile.rules(),
            (
                {"action": "*", "resource": "*", "effect": "deny"},
                {"action": "read", "resource": "*", "effect": "allow"},
            ),
        )


if __name__ == "__main__":
    unittest.main()
