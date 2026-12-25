"""Direct public-interface tests for OpenCode adapter role configuration."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from opencode_adapter import PermissionProfile, prepare_role


@pytest.fixture
def run_root(tmp_path: Path) -> Path:
    directory = tmp_path / "run"
    directory.mkdir()
    return directory


@pytest.fixture
def config_path(run_root: Path) -> Path:
    return run_root / ".opencode" / "opencode.json"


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
