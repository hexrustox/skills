"""Direct tests at the OpenCode adapter permission-profile seam."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from opencode_adapter import PermissionProfile, prepare_role

RenderRole = Callable[[PermissionProfile], tuple[str, list[dict[str, str]]]]
RenderPermissions = Callable[[PermissionProfile], list[dict[str, str]]]


@pytest.fixture
def rendered_role(tmp_path: Path) -> RenderRole:
    count = 0

    def render(profile: PermissionProfile) -> tuple[str, list[dict[str, str]]]:
        nonlocal count
        count += 1
        directory = tmp_path / f"render-{count}"
        directory.mkdir()
        role = prepare_role("test-role", "Test agent.", directory, profile)
        document = json.loads(
            (directory / ".opencode" / "opencode.json").read_text(encoding="utf-8")
        )
        return role.agent_name, document["agents"][role.agent_name]["permissions"]

    return render


@pytest.fixture
def rendered_permissions(rendered_role: RenderRole) -> RenderPermissions:
    def render(profile: PermissionProfile) -> list[dict[str, str]]:
        return rendered_role(profile)[1]

    return render


@pytest.mark.parametrize(
    "retired",
    ["allow", "deny", "allow_path", "deny_path", "rules"],
)
def test_raw_rule_interface_is_not_public(retired: str) -> None:
    profile = PermissionProfile("/run/case")

    assert not hasattr(profile, retired)


def test_directory_scope_grants_contained_descendants_only() -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_directory("read", "workspace")

    assert profile.allows("read", "workspace/file.txt")
    assert profile.allows("read", "workspace/nested/file.txt")
    assert profile.allows("read", "/run/case/workspace/file.txt")
    assert not profile.allows("read", "other.txt")
    assert not profile.allows("read", "workspace/../secret.txt")
    assert not profile.allows("read", "../secret.txt")
    assert not profile.allows("read", "/run/other/file.txt")
    assert not profile.allows("edit", "workspace/file.txt")


def test_exclusions_carve_broad_scopes_and_allowed_files_reallow() -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_directory("read", ".", exclude=(".opencode",))
    profile.allow_file("read", ".opencode/allowed.txt")
    profile.allow_file("edit", "grade.json")

    assert profile.allows("read", "prompt.md")
    assert profile.allows("read", "workspace/nested/file.txt")
    assert not profile.allows("read", ".opencode/opencode.json")
    assert not profile.allows("read", ".opencode/skills/my-skill/SKILL.md")
    assert profile.allows("read", ".opencode/allowed.txt")
    assert profile.allows("edit", "grade.json")
    assert not profile.allows("edit", "other.json")
    assert not profile.allows("edit", "grade.json/child")
    assert not profile.allows("edit", "prompt.md")


def test_directory_exclusions_are_relative_to_the_granted_scope() -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_directory("read", ".")
    profile.allow_directory("read", "workspace", exclude=("secret",))

    assert profile.allows("read", "workspace/open.txt")
    assert not profile.allows("read", "workspace/secret/file.txt")
    assert profile.allows("read", "secret/file.txt")
    assert profile.allows("read", "other.txt")


def test_narrower_scopes_override_broader_exclusions_and_grants() -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_directory("read", ".")
    profile.exclude("read", "workspace/secret")
    profile.allow_directory("read", "workspace/secret/public")

    assert profile.allows("read", "workspace/open.txt")
    assert not profile.allows("read", "workspace/secret/private.txt")
    assert profile.allows("read", "workspace/secret/public/file.txt")


def test_action_wide_capabilities_and_allowed_skills() -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_action("glob")
    profile.allow_action("grep")
    profile.allow_skill("my-skill")
    profile.allow_skill("competitor-skill")

    assert profile.allows("glob", "workspace/file.txt")
    assert profile.allows("glob", "../outside")
    assert profile.allows("grep", ".")
    assert not profile.allows("bash", "workspace/file.txt")
    assert not profile.allows("read", "workspace/file.txt")
    assert profile.allows("skill", "my-skill")
    assert profile.allows("skill", "competitor-skill")
    assert not profile.allows("skill", "other-skill")


def test_allowed_subagents_match_agent_ids_not_paths() -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_subagent("output-eval-target-*")
    profile.allow_subagent("reviewer")

    assert profile.allows("subagent", "output-eval-target-abc")
    assert profile.allows("subagent", "reviewer")
    assert not profile.allows("subagent", "general")
    assert not profile.allows("bash", "reviewer")


def test_own_subagent_grant_uses_the_generated_role_id(
    rendered_role: RenderRole,
) -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_own_subagent()

    agent_name, permissions = rendered_role(profile)

    assert {"action": "subagent", "resource": agent_name, "effect": "allow"} in (
        permissions
    )
    assert not profile.allows("subagent", "general")


@pytest.mark.parametrize(
    "declare",
    [
        pytest.param(
            lambda profile: profile.allow_directory("bash", "."),
            id="allow-directory-bash",
        ),
        pytest.param(
            lambda profile: profile.exclude("write", "file.txt"),
            id="exclude-write",
        ),
        pytest.param(
            lambda profile: profile.allow_file("glob", "file.txt"),
            id="allow-file-glob",
        ),
        pytest.param(
            lambda profile: profile.allow_action("bash"),
            id="allow-action-bash",
        ),
        pytest.param(
            lambda profile: profile.allow_action("read"),
            id="allow-action-read",
        ),
        pytest.param(
            lambda profile: profile.allow_directory("read", "../outside"),
            id="allow-directory-parent",
        ),
        pytest.param(
            lambda profile: profile.allow_file("edit", "wild*card.txt"),
            id="allow-file-wildcard",
        ),
    ],
)
def test_unsupported_actions_and_invalid_declarations_are_rejected(
    declare: Callable[[PermissionProfile], None],
) -> None:
    profile = PermissionProfile("/run/case")

    with pytest.raises(ValueError):
        declare(profile)


@pytest.mark.parametrize(
    "exclusion",
    [
        pytest.param("../outside", id="parent-directory"),
        pytest.param("../../outside", id="grandparent-directory"),
        pytest.param("wild*card.txt", id="wildcard"),
    ],
)
def test_invalid_directory_exclusions_are_rejected(exclusion: str) -> None:
    profile = PermissionProfile("/run/case")

    with pytest.raises(ValueError):
        profile.allow_directory("read", "workspace", exclude=(exclusion,))

    assert not profile.allows("read", "workspace/file.txt")


def test_invalid_skill_subagent_and_base_directory_declarations_are_rejected() -> None:
    profile = PermissionProfile("/run/case")

    profile.allow_skill("my-skill")
    with pytest.raises(ValueError):
        profile.allow_skill("")
    profile.allow_subagent("reviewer")
    with pytest.raises(ValueError):
        profile.allow_subagent("")
    with pytest.raises(ValueError):
        PermissionProfile().allows("read", "file.txt")
    with pytest.raises(ValueError):
        PermissionProfile().allow_directory("read", ".")


def test_action_wide_and_skill_declarations_need_no_base_directory(
    rendered_permissions: RenderPermissions,
) -> None:
    profile = PermissionProfile()
    profile.allow_action("glob")
    profile.allow_action("grep")
    profile.allow_skill("my-skill")
    profile.allow_skill("competitor-skill")

    assert tuple(rendered_permissions(profile)) == (
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "glob", "resource": "*", "effect": "allow"},
        {"action": "grep", "resource": "*", "effect": "allow"},
        {"action": "skill", "resource": "my-skill", "effect": "allow"},
        {
            "action": "skill",
            "resource": "competitor-skill",
            "effect": "allow",
        },
    )
    assert profile.allows("skill", "my-skill")
    assert not profile.allows("skill", "other-skill")


def test_subagent_declarations_need_no_base_directory(
    rendered_permissions: RenderPermissions,
) -> None:
    profile = PermissionProfile()
    profile.allow_subagent("output-eval-target-*")
    profile.allow_subagent("reviewer")

    assert tuple(rendered_permissions(profile)) == (
        {"action": "*", "resource": "*", "effect": "deny"},
        {
            "action": "subagent",
            "resource": "output-eval-target-*",
            "effect": "allow",
        },
        {"action": "subagent", "resource": "reviewer", "effect": "allow"},
    )
    assert profile.allows("subagent", "output-eval-target-abc")
    assert profile.allows("subagent", "reviewer")
    assert not profile.allows("subagent", "general")


def test_composed_rules_use_deny_all_and_specificity_ordering(
    rendered_permissions: RenderPermissions,
) -> None:
    profile = PermissionProfile("/run/case")
    profile.allow_directory("read", "workspace")
    profile.exclude("read", "workspace/secret")
    profile.allow_file("read", "workspace/secret/allowed.txt")
    profile.allow_action("glob")
    profile.allow_action("grep")
    profile.allow_skill("my-skill")

    assert tuple(rendered_permissions(profile)) == (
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
    )
    assert profile.allows("read", "workspace/secret/allowed.txt")
    assert not profile.allows("read", "workspace/secret/other.txt")
    assert profile.allows("read", "workspace/open.txt")


@pytest.mark.parametrize(
    ("action", "path", "expected"),
    [
        pytest.param(
            "read",
            "workspace/file.txt",
            True,
            id="read-workspace-file-allowed",
        ),
        pytest.param(
            "read",
            "workspace/secret/private.txt",
            False,
            id="read-workspace-secret-denied",
        ),
        pytest.param("read", "../outside.txt", False, id="read-outside-denied"),
        pytest.param(
            "edit",
            "workspace/result.md",
            True,
            id="edit-workspace-result-allowed",
        ),
        pytest.param(
            "edit",
            "workspace/other.md",
            False,
            id="edit-workspace-other-denied",
        ),
        pytest.param(
            "glob",
            "workspace/file.txt",
            True,
            id="glob-workspace-file-allowed",
        ),
        pytest.param("glob", "../outside.txt", True, id="glob-outside-allowed"),
        pytest.param("glob", ".", True, id="glob-dot-allowed"),
        pytest.param("skill", "my-skill", True, id="skill-my-skill-allowed"),
        pytest.param(
            "skill",
            "other-skill",
            False,
            id="skill-other-skill-denied",
        ),
    ],
)
def test_effective_access_agrees_with_rendered_rules(
    action: str,
    path: str,
    expected: bool,
    rendered_permissions: RenderPermissions,
) -> None:
    base = "/run/case"
    profile = PermissionProfile(base)
    profile.allow_directory("read", "workspace")
    profile.exclude("read", "workspace/secret")
    profile.allow_file("edit", "workspace/result.md")
    profile.allow_action("glob")
    profile.allow_skill("my-skill")
    rules = tuple(rendered_permissions(profile))

    assert profile.allows(action, path) == expected
    assert _rules_allow(rules, base, action, path) == expected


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
