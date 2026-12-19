"""Direct public-interface tests for OpenCode adapter agent configuration."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from opencode_adapter import OpenCodeError, PermissionProfile, prepare_role


class PrepareRoleConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp, ignore_errors=True)
        self.run_root = self.temp / "run"
        self.run_root.mkdir()

    def config_path(self) -> Path:
        return self.run_root / ".opencode" / "opencode.json"

    def test_prepare_role_writes_config_with_expected_shape_and_format(
        self,
    ) -> None:
        profile = PermissionProfile(self.run_root)
        profile.allow_directory("read", ".")
        profile.allow_file("edit", "output.md")

        role = prepare_role(
            "test-agent",
            "Isolated test agent.",
            self.run_root,
            profile,
        )

        self.assertRegex(role.agent_name, r"^test-agent-[0-9a-f]{32}$")
        text = self.config_path().read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(
            text,
            json.dumps(
                {
                    "$schema": "https://opencode.ai/config.json",
                    "agents": {
                        role.agent_name: {
                            "description": "Isolated test agent.",
                            "mode": "primary",
                            "permissions": [
                                {"action": "*", "resource": "*", "effect": "deny"},
                                {"action": "read", "resource": "*", "effect": "allow"},
                                {
                                    "action": "read",
                                    "resource": f"{self.run_root}/*",
                                    "effect": "allow",
                                },
                                {
                                    "action": "edit",
                                    "resource": "output.md",
                                    "effect": "allow",
                                },
                                {
                                    "action": "edit",
                                    "resource": f"{self.run_root}/output.md",
                                    "effect": "allow",
                                },
                            ],
                        }
                    },
                },
                indent=2,
            )
            + "\n",
        )

    def test_renders_a_declarative_permission_profile(self) -> None:
        profile = PermissionProfile(self.run_root)
        profile.allow_directory("read", ".", exclude=("secret.txt",))
        profile.allow_file("edit", "output.md")
        profile.allow_action("glob")
        profile.allow_skill("my-skill")

        role = prepare_role(
            "test-agent",
            "Declarative test agent.",
            self.run_root,
            profile,
        )

        document = json.loads(self.config_path().read_text(encoding="utf-8"))
        definition = document["agents"][role.agent_name]
        self.assertEqual(definition["permissions"][0]["effect"], "deny")
        self.assertEqual(
            definition["permissions"][0]["resource"],
            "*",
        )
        self.assertIn(
            {"action": "read", "resource": "secret.txt", "effect": "deny"},
            definition["permissions"],
        )
        self.assertIn(
            {"action": "edit", "resource": "output.md", "effect": "allow"},
            definition["permissions"],
        )
        self.assertIn(
            {"action": "glob", "resource": "*", "effect": "allow"},
            definition["permissions"],
        )
        self.assertEqual(
            definition["permissions"][-1],
            {"action": "skill", "resource": "my-skill", "effect": "allow"},
        )

    def test_creates_missing_parent_directories(self) -> None:
        directory = self.temp / "missing" / "run"

        role = prepare_role(
            "test-agent",
            "Missing parent agent.",
            directory,
            PermissionProfile(),
        )

        self.assertTrue((directory / ".opencode" / "opencode.json").is_file())
        self.assertTrue(role.agent_name.startswith("test-agent-"))

    def test_overwrites_existing_configuration(self) -> None:
        prepare_role(
            "first-agent",
            "First agent.",
            self.run_root,
            PermissionProfile(),
        )

        second = prepare_role(
            "second-agent",
            "Second agent.",
            self.run_root,
            PermissionProfile(),
        )

        document = json.loads(self.config_path().read_text(encoding="utf-8"))
        self.assertEqual(list(document["agents"]), [second.agent_name])
        self.assertEqual(
            document["agents"][second.agent_name]["description"], "Second agent."
        )

    def test_filesystem_failure_raises_adapter_error_with_cause(self) -> None:
        (self.run_root / ".opencode").write_text("not a directory", encoding="utf-8")

        with self.assertRaises(OpenCodeError) as caught:
            prepare_role(
                "test-agent",
                "Blocked agent.",
                self.run_root,
                PermissionProfile(),
            )

        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertIn(str(self.run_root), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
