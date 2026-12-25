"""Direct public-interface tests for OpenCode adapter role configuration."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from opencode_adapter import OpenCodeError, PermissionProfile, prepare_role


@pytest.fixture
def run_root(tmp_path: Path) -> Path:
    directory = tmp_path / "run"
    directory.mkdir()
    return directory


@pytest.fixture
def config_path(run_root: Path) -> Path:
    return run_root / ".opencode" / "opencode.json"


def test_prepare_role_writes_config_with_expected_shape_and_format(
    run_root: Path,
    config_path: Path,
) -> None:
    profile = PermissionProfile(run_root)
    profile.allow_directory("read", ".")
    profile.allow_file("edit", "output.md")

    role = prepare_role(
        "test-agent",
        "Isolated test agent.",
        run_root,
        profile,
    )

    assert re.search(r"^test-agent-[0-9a-f]{32}$", role.agent_name)
    text = config_path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert (
        text
        == json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "agents": {
                    role.agent_name: {
                        "description": "Isolated test agent.",
                        "mode": "all",
                        "permissions": [
                            {"action": "*", "resource": "*", "effect": "deny"},
                            {"action": "read", "resource": "*", "effect": "allow"},
                            {
                                "action": "read",
                                "resource": f"{run_root}/*",
                                "effect": "allow",
                            },
                            {
                                "action": "edit",
                                "resource": "output.md",
                                "effect": "allow",
                            },
                            {
                                "action": "edit",
                                "resource": f"{run_root}/output.md",
                                "effect": "allow",
                            },
                        ],
                    }
                },
            },
            indent=2,
        )
        + "\n"
    )


def test_renders_a_declarative_permission_profile(
    run_root: Path,
    config_path: Path,
) -> None:
    profile = PermissionProfile(run_root)
    profile.allow_directory("read", ".", exclude=("secret.txt",))
    profile.allow_file("edit", "output.md")
    profile.allow_action("glob")
    profile.allow_skill("my-skill")

    role = prepare_role(
        "test-agent",
        "Declarative test agent.",
        run_root,
        profile,
    )

    document = json.loads(config_path.read_text(encoding="utf-8"))
    definition = document["agents"][role.agent_name]
    assert definition["permissions"][0]["effect"] == "deny"
    assert definition["permissions"][0]["resource"] == "*"
    assert {"action": "read", "resource": "secret.txt", "effect": "deny"} in (
        definition["permissions"]
    )
    assert {"action": "edit", "resource": "output.md", "effect": "allow"} in (
        definition["permissions"]
    )
    assert {"action": "glob", "resource": "*", "effect": "allow"} in (
        definition["permissions"]
    )
    assert definition["permissions"][-1] == {
        "action": "skill",
        "resource": "my-skill",
        "effect": "allow",
    }


def test_creates_missing_parent_directories(tmp_path: Path) -> None:
    directory = tmp_path / "missing" / "run"

    role = prepare_role(
        "test-agent",
        "Missing parent agent.",
        directory,
        PermissionProfile(),
    )

    assert (directory / ".opencode" / "opencode.json").is_file()
    assert role.agent_name.startswith("test-agent-")


def test_overwrites_existing_configuration(
    run_root: Path,
    config_path: Path,
) -> None:
    prepare_role(
        "first-agent",
        "First agent.",
        run_root,
        PermissionProfile(),
    )

    second = prepare_role(
        "second-agent",
        "Second agent.",
        run_root,
        PermissionProfile(),
    )

    document = json.loads(config_path.read_text(encoding="utf-8"))
    assert list(document["agents"]) == [second.agent_name]
    assert document["agents"][second.agent_name]["description"] == "Second agent."


def test_filesystem_failure_raises_adapter_error_with_cause(run_root: Path) -> None:
    (run_root / ".opencode").write_text("not a directory", encoding="utf-8")

    with pytest.raises(OpenCodeError) as caught:
        prepare_role(
            "test-agent",
            "Blocked agent.",
            run_root,
            PermissionProfile(),
        )

    assert isinstance(caught.value.__cause__, OSError)
    assert str(run_root) in str(caught.value)
