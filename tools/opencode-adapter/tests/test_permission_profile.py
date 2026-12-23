"""Direct tests at the OpenCode adapter permission-profile seam."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from opencode_adapter import PermissionProfile, prepare_role


def _rendered_role(profile: PermissionProfile) -> tuple[str, list[dict[str, str]]]:
    directory = Path(tempfile.mkdtemp())
    try:
        role = prepare_role("test-role", "Test agent.", directory, profile)
        document = json.loads(
            (directory / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )
        return role.agent_name, document["agents"][role.agent_name]["permissions"]
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def _rendered_permissions(profile: PermissionProfile) -> list[dict[str, str]]:
    return _rendered_role(profile)[1]


class DeclarativePermissionProfileTest(unittest.TestCase):
    def test_raw_rule_interface_is_not_public(self) -> None:
        profile = PermissionProfile("/run/case")

        for retired in ("allow", "deny", "allow_path", "deny_path", "rules"):
            with self.subTest(retired=retired):
                self.assertFalse(hasattr(profile, retired))

    def test_directory_scope_grants_contained_descendants_only(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_directory("read", "workspace")

        self.assertTrue(profile.allows("read", "workspace/file.txt"))
        self.assertTrue(profile.allows("read", "workspace/nested/file.txt"))
        self.assertTrue(profile.allows("read", "/run/case/workspace/file.txt"))
        self.assertFalse(profile.allows("read", "other.txt"))
        self.assertFalse(profile.allows("read", "workspace/../secret.txt"))
        self.assertFalse(profile.allows("read", "../secret.txt"))
        self.assertFalse(profile.allows("read", "/run/other/file.txt"))
        self.assertFalse(profile.allows("edit", "workspace/file.txt"))

    def test_exclusions_carve_broad_scopes_and_allowed_files_reallow(
        self,
    ) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_directory("read", ".", exclude=(".opencode",))
        profile.allow_file("read", ".opencode/allowed.txt")
        profile.allow_file("edit", "grade.json")

        self.assertTrue(profile.allows("read", "prompt.md"))
        self.assertTrue(profile.allows("read", "workspace/nested/file.txt"))
        self.assertFalse(profile.allows("read", ".opencode/opencode.json"))
        self.assertFalse(profile.allows("read", ".opencode/skills/my-skill/SKILL.md"))
        self.assertTrue(profile.allows("read", ".opencode/allowed.txt"))
        self.assertTrue(profile.allows("edit", "grade.json"))
        self.assertFalse(profile.allows("edit", "other.json"))
        self.assertFalse(profile.allows("edit", "grade.json/child"))
        self.assertFalse(profile.allows("edit", "prompt.md"))

    def test_directory_exclusions_are_relative_to_the_granted_scope(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_directory("read", ".")
        profile.allow_directory("read", "workspace", exclude=("secret",))

        self.assertTrue(profile.allows("read", "workspace/open.txt"))
        self.assertFalse(profile.allows("read", "workspace/secret/file.txt"))
        self.assertTrue(profile.allows("read", "secret/file.txt"))
        self.assertTrue(profile.allows("read", "other.txt"))

    def test_narrower_scopes_override_broader_exclusions_and_grants(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_directory("read", ".")
        profile.exclude("read", "workspace/secret")
        profile.allow_directory("read", "workspace/secret/public")

        self.assertTrue(profile.allows("read", "workspace/open.txt"))
        self.assertFalse(profile.allows("read", "workspace/secret/private.txt"))
        self.assertTrue(profile.allows("read", "workspace/secret/public/file.txt"))

    def test_action_wide_capabilities_and_allowed_skills(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_action("glob")
        profile.allow_action("grep")
        profile.allow_skill("my-skill")
        profile.allow_skill("competitor-skill")

        self.assertTrue(profile.allows("glob", "workspace/file.txt"))
        self.assertTrue(profile.allows("glob", "../outside"))
        self.assertTrue(profile.allows("grep", "."))
        self.assertFalse(profile.allows("bash", "workspace/file.txt"))
        self.assertFalse(profile.allows("read", "workspace/file.txt"))
        self.assertTrue(profile.allows("skill", "my-skill"))
        self.assertTrue(profile.allows("skill", "competitor-skill"))
        self.assertFalse(profile.allows("skill", "other-skill"))

    def test_allowed_subagents_match_agent_ids_not_paths(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_subagent("output-eval-target-*")
        profile.allow_subagent("reviewer")

        self.assertTrue(profile.allows("subagent", "output-eval-target-abc"))
        self.assertTrue(profile.allows("subagent", "reviewer"))
        self.assertFalse(profile.allows("subagent", "general"))
        self.assertFalse(profile.allows("bash", "reviewer"))

    def test_own_subagent_grant_uses_the_generated_role_id(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_own_subagent()

        agent_name, permissions = _rendered_role(profile)

        self.assertIn(
            {"action": "subagent", "resource": agent_name, "effect": "allow"},
            permissions,
        )
        self.assertFalse(profile.allows("subagent", "general"))

    def test_unsupported_actions_and_invalid_declarations_are_rejected(self) -> None:
        profile = PermissionProfile("/run/case")

        for declare in (
            lambda: profile.allow_directory("bash", "."),
            lambda: profile.exclude("write", "file.txt"),
            lambda: profile.allow_file("glob", "file.txt"),
            lambda: profile.allow_action("bash"),
            lambda: profile.allow_action("read"),
            lambda: profile.allow_directory("read", "../outside"),
            lambda: profile.allow_file("edit", "wild*card.txt"),
        ):
            with self.subTest(declare=declare), self.assertRaises(ValueError):
                declare()

        invalid_exclusion = PermissionProfile("/run/case")
        for exclusion in ("../outside", "../../outside", "wild*card.txt"):
            with self.subTest(exclusion=exclusion), self.assertRaises(ValueError):
                invalid_exclusion.allow_directory(
                    "read", "workspace", exclude=(exclusion,)
                )
        self.assertFalse(invalid_exclusion.allows("read", "workspace/file.txt"))

        profile.allow_skill("my-skill")
        with self.assertRaises(ValueError):
            profile.allow_skill("")
        profile.allow_subagent("reviewer")
        with self.assertRaises(ValueError):
            profile.allow_subagent("")
        with self.assertRaises(ValueError):
            PermissionProfile().allows("read", "file.txt")
        with self.assertRaises(ValueError):
            PermissionProfile().allow_directory("read", ".")

    def test_action_wide_and_skill_declarations_need_no_base_directory(self) -> None:
        profile = PermissionProfile()
        profile.allow_action("glob")
        profile.allow_action("grep")
        profile.allow_skill("my-skill")
        profile.allow_skill("competitor-skill")

        self.assertEqual(
            tuple(_rendered_permissions(profile)),
            (
                {"action": "*", "resource": "*", "effect": "deny"},
                {"action": "glob", "resource": "*", "effect": "allow"},
                {"action": "grep", "resource": "*", "effect": "allow"},
                {"action": "skill", "resource": "my-skill", "effect": "allow"},
                {
                    "action": "skill",
                    "resource": "competitor-skill",
                    "effect": "allow",
                },
            ),
        )
        self.assertTrue(profile.allows("skill", "my-skill"))
        self.assertFalse(profile.allows("skill", "other-skill"))

    def test_subagent_declarations_need_no_base_directory(self) -> None:
        profile = PermissionProfile()
        profile.allow_subagent("output-eval-target-*")
        profile.allow_subagent("reviewer")

        self.assertEqual(
            tuple(_rendered_permissions(profile)),
            (
                {"action": "*", "resource": "*", "effect": "deny"},
                {
                    "action": "subagent",
                    "resource": "output-eval-target-*",
                    "effect": "allow",
                },
                {"action": "subagent", "resource": "reviewer", "effect": "allow"},
            ),
        )
        self.assertTrue(profile.allows("subagent", "output-eval-target-abc"))
        self.assertTrue(profile.allows("subagent", "reviewer"))
        self.assertFalse(profile.allows("subagent", "general"))

    def test_composed_rules_use_deny_all_and_specificity_ordering(self) -> None:
        profile = PermissionProfile("/run/case")
        profile.allow_directory("read", "workspace")
        profile.exclude("read", "workspace/secret")
        profile.allow_file("read", "workspace/secret/allowed.txt")
        profile.allow_action("glob")
        profile.allow_action("grep")
        profile.allow_skill("my-skill")

        self.assertEqual(
            tuple(_rendered_permissions(profile)),
            (
                {"action": "*", "resource": "*", "effect": "deny"},
                {"action": "glob", "resource": "*", "effect": "allow"},
                {"action": "grep", "resource": "*", "effect": "allow"},
                {"action": "read", "resource": "workspace/*", "effect": "allow"},
                {
                    "action": "read",
                    "resource": "/run/case/workspace/*",
                    "effect": "allow",
                },
                {
                    "action": "read",
                    "resource": "workspace/secret",
                    "effect": "deny",
                },
                {
                    "action": "read",
                    "resource": "/run/case/workspace/secret",
                    "effect": "deny",
                },
                {
                    "action": "read",
                    "resource": "workspace/secret/*",
                    "effect": "deny",
                },
                {
                    "action": "read",
                    "resource": "/run/case/workspace/secret/*",
                    "effect": "deny",
                },
                {
                    "action": "read",
                    "resource": "workspace/secret/allowed.txt",
                    "effect": "allow",
                },
                {
                    "action": "read",
                    "resource": "/run/case/workspace/secret/allowed.txt",
                    "effect": "allow",
                },
                {"action": "skill", "resource": "my-skill", "effect": "allow"},
            ),
        )
        self.assertTrue(profile.allows("read", "workspace/secret/allowed.txt"))
        self.assertFalse(profile.allows("read", "workspace/secret/other.txt"))
        self.assertTrue(profile.allows("read", "workspace/open.txt"))

    def test_effective_access_agrees_with_rendered_rules(self) -> None:
        base = "/run/case"
        profile = PermissionProfile(base)
        profile.allow_directory("read", "workspace")
        profile.exclude("read", "workspace/secret")
        profile.allow_file("edit", "workspace/result.md")
        profile.allow_action("glob")
        profile.allow_skill("my-skill")
        rules = tuple(_rendered_permissions(profile))
        cases = (
            ("read", "workspace/file.txt", True),
            ("read", "workspace/secret/private.txt", False),
            ("read", "../outside.txt", False),
            ("edit", "workspace/result.md", True),
            ("edit", "workspace/other.md", False),
            ("glob", "workspace/file.txt", True),
            ("glob", "../outside.txt", True),
            ("glob", ".", True),
            ("skill", "my-skill", True),
            ("skill", "other-skill", False),
        )
        for action, path, expected in cases:
            with self.subTest(action=action, path=path):
                self.assertEqual(profile.allows(action, path), expected)
                self.assertEqual(
                    _rules_allow(rules, base, action, path),
                    expected,
                )


def _rules_allow(
    rules: tuple[dict[str, str], ...],
    base: str,
    action: str,
    path: str,
) -> bool:
    if action == "skill":
        target = path
        relative = None
    else:
        target = os.path.normpath(
            path if os.path.isabs(path) else os.path.join(base, path)
        )
        candidate = os.path.relpath(target, base)
        relative = (
            None
            if candidate == ".."
            or candidate.startswith(f"..{os.sep}")
            or target == os.path.normpath(base)
            else candidate.replace(os.sep, "/")
        )
    effect = "deny"
    for rule in rules:
        if rule["action"] not in {"*", action}:
            continue
        resource = rule["resource"]
        if action == "skill" or resource.startswith("/"):
            matches = _glob(resource, target)
        elif action in {"glob", "grep"} and resource == "*":
            matches = True
        else:
            matches = relative is not None and _glob(resource, relative)
        if matches:
            effect = rule["effect"]
    return effect == "allow"


def _glob(pattern: str, value: str) -> bool:
    regex = "".join(
        ".*" if character == "*" else "." if character == "?" else re.escape(character)
        for character in pattern
    )
    return re.fullmatch(regex, value) is not None


if __name__ == "__main__":
    unittest.main()
