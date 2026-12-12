"""Run one skill's evaluation cases in isolated target workspaces."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from skill_evaluation.suite import (
    ASSERTION_FILE,
    EVAL_FILE,
    FIXTURE_DIR,
    EvalCase,
    EvalSuite,
)
from skill_evaluation.transcript import extract_final_output, interpret_transcript

RUN_ROOT = Path("/tmp") / "skill-evaluation"
RUN_ROOT_ENV = "SKILL_EVALUATION_RUN_ROOT"
RUN_PREFIX = "run-"
TARGET_AGENT_PREFIX = "skill-evaluation-target"
CASE_CONFIG = Path(".opencode") / "opencode.json"
SKILLS_RELATIVE_PATH = Path(".opencode") / "skills"
RUNTIME_DIRECTORIES = ("references", "scripts", "assets", "agents")
WORKSPACE = "workspace"
PROMPT_NAME = "prompt.md"
OUTPUT_NAME = "output.md"
TRANSCRIPT_NAME = "transcript.jsonl"
STDERR_NAME = "stderr.txt"
PROTECTED_EDIT_PATHS = (
    ".opencode",
    ".opencode/*",
    "opencode.json",
    "opencode.jsonc",
    "AGENTS.md",
    "CLAUDE.md",
)
DENIED_ACTIONS = (
    "external_directory",
    "shell",
    "webfetch",
    "websearch",
    "subagent",
    "question",
    "mcp",
    "opencode_list_mcp_resources",
    "opencode_read_mcp_resource",
    "generate_image",
    "execute",
)


class EvaluationError(Exception):
    """Raised when an evaluation run cannot be prepared or launched."""


class LoadState(StrEnum):
    """The user-visible outcome of one case's skill-load check."""

    LOADED = "LOADED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class CaseResult:
    """One case's load status and artifact directory."""

    case_id: str
    state: LoadState
    duration: float
    directory: Path
    note: str | None = None
    error: str | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvaluationReport:
    """The complete outcome of one evaluation invocation."""

    skill_id: str
    model: str
    run_root: Path
    results: tuple[CaseResult, ...]
    total_duration: float

    @property
    def loaded(self) -> int:
        return sum(result.state is LoadState.LOADED for result in self.results)

    @property
    def errored(self) -> int:
        return sum(result.state is LoadState.ERROR for result in self.results)

    @property
    def exit_code(self) -> int:
        return 2 if self.errored else 0


@dataclass(frozen=True)
class TargetRun:
    """The captured outcome of one target process."""

    returncode: int
    stdout: str
    stderr: str


def create_run_root() -> Path:
    """Create the shared directory for one evaluation invocation."""
    root = Path(os.environ.get(RUN_ROOT_ENV, str(RUN_ROOT)))
    try:
        root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=root))
    except OSError as error:
        raise EvaluationError(
            f"could not create a run directory in {root}: {error}"
        ) from error


def evaluate_cases(
    suite: EvalSuite,
    model: str,
    *,
    standalone: bool = False,
) -> EvaluationReport:
    """Run every case in a fresh workspace and collect the load results."""
    run_root = create_run_root()
    started = time.monotonic()
    results = tuple(
        _evaluate_case(suite, case, run_root, model, standalone) for case in suite.cases
    )
    return EvaluationReport(
        skill_id=suite.skill_id,
        model=model,
        run_root=run_root,
        results=results,
        total_duration=time.monotonic() - started,
    )


def _evaluate_case(
    suite: EvalSuite,
    case: EvalCase,
    run_root: Path,
    model: str,
    standalone: bool,
) -> CaseResult:
    started = time.monotonic()
    directory = run_root / case.identifier
    try:
        _prepare_case(suite, case, directory)
    except (EvaluationError, OSError) as error:
        return CaseResult(
            case_id=case.identifier,
            state=LoadState.ERROR,
            duration=time.monotonic() - started,
            directory=directory,
            error=str(error),
        )

    workspace = directory / WORKSPACE
    agent_name = _agent_name()
    try:
        _write_target_config(workspace, agent_name, suite.skill_id)
        run = _run_target(
            workspace,
            agent_name,
            model,
            _combined_prompt(suite.skill_id, case.prompt),
            standalone=standalone,
        )
        (directory / TRANSCRIPT_NAME).write_text(run.stdout, encoding="utf-8")
        (directory / STDERR_NAME).write_text(run.stderr, encoding="utf-8")
        (directory / OUTPUT_NAME).write_text(
            extract_final_output(run.stdout), encoding="utf-8"
        )
    except (EvaluationError, OSError) as error:
        return CaseResult(
            case_id=case.identifier,
            state=LoadState.ERROR,
            duration=time.monotonic() - started,
            directory=directory,
            error=str(error),
        )

    load = interpret_transcript(run.stdout, run.returncode, suite.skill_id)
    return CaseResult(
        case_id=case.identifier,
        state=LoadState.LOADED if load.loaded else LoadState.ERROR,
        duration=time.monotonic() - started,
        directory=directory,
        note=load.note,
        error=load.error,
        diagnostics=load.diagnostics,
    )


def _prepare_case(suite: EvalSuite, case: EvalCase, directory: Path) -> None:
    try:
        directory.mkdir()
    except OSError as error:
        raise EvaluationError(
            f"could not create case directory {directory}: {error}"
        ) from error

    shutil.copy2(case.path / EVAL_FILE, directory / EVAL_FILE)
    shutil.copy2(case.path / ASSERTION_FILE, directory / ASSERTION_FILE)
    (directory / PROMPT_NAME).write_text(case.prompt, encoding="utf-8")

    workspace = directory / WORKSPACE
    workspace.mkdir()
    _copy_fixtures(case, workspace)
    _install_skill(suite.skill_dir, suite.skill_id, workspace)


def _copy_fixtures(case: EvalCase, workspace: Path) -> None:
    for fixture in case.fixtures:
        source = case.path / FIXTURE_DIR / fixture.source
        destination = workspace / fixture.destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _install_skill(skill_dir: Path, skill_id: str, workspace: Path) -> None:
    target = workspace / SKILLS_RELATIVE_PATH / skill_id
    target.mkdir(parents=True)
    shutil.copy2(skill_dir / "SKILL.md", target / "SKILL.md")
    for name in RUNTIME_DIRECTORIES:
        source = skill_dir / name
        if source.is_symlink():
            raise EvaluationError(
                f"skill runtime resource must not be a symlink: {source}"
            )
        if not source.exists():
            continue
        if not source.is_dir():
            raise EvaluationError(
                f"skill runtime resource must be a directory: {source}"
            )
        shutil.copytree(source, target / name)


def _write_target_config(workspace: Path, agent_name: str, skill_id: str) -> None:
    config_path = workspace / CASE_CONFIG
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config = {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "description": "Isolated skill output evaluation target.",
                "mode": "primary",
                "permissions": _target_permissions(workspace, skill_id),
            }
        },
    }
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def _target_permissions(workspace: Path, skill_id: str) -> list[dict[str, str]]:
    absolute = str(workspace)
    permissions = [
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "read", "resource": "*", "effect": "allow"},
        {"action": "read", "resource": f"{absolute}/*", "effect": "allow"},
        {"action": "read", "resource": ".opencode/skills/*", "effect": "allow"},
        {
            "action": "read",
            "resource": f"{absolute}/.opencode/skills/*",
            "effect": "allow",
        },
        {"action": "glob", "resource": "*", "effect": "allow"},
        {"action": "grep", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": f"{absolute}/*", "effect": "allow"},
    ]
    for path in PROTECTED_EDIT_PATHS:
        permissions.append({"action": "edit", "resource": path, "effect": "deny"})
        permissions.append(
            {"action": "edit", "resource": f"{absolute}/{path}", "effect": "deny"}
        )
    permissions.append({"action": "skill", "resource": skill_id, "effect": "allow"})
    for action in DENIED_ACTIONS:
        permissions.append({"action": action, "resource": "*", "effect": "deny"})
    return permissions


def _agent_name() -> str:
    return f"{TARGET_AGENT_PREFIX}-{uuid.uuid4().hex}"


def _combined_prompt(skill_id: str, prompt: str) -> str:
    return (
        f"Use the skill tool to load the {skill_id} skill, then complete this request.\n"
        f"\n{prompt}"
    )


def _run_target(
    workspace: Path,
    agent_name: str,
    model: str,
    prompt: str,
    *,
    standalone: bool,
) -> TargetRun:
    command = [
        "opencode",
        "run",
        "--format",
        "json",
        "--agent",
        agent_name,
        "--model",
        model,
        "--archived",
    ]
    if standalone:
        command.append("--standalone")
    try:
        process = subprocess.Popen(
            command,
            cwd=workspace,
            env={**os.environ, "PWD": str(workspace)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        raise EvaluationError(
            f"could not run OpenCode in {workspace}: {error}"
        ) from error

    stdout, stderr = process.communicate(input=prompt)
    return TargetRun(returncode=process.returncode, stdout=stdout, stderr=stderr)


def format_report(report: EvaluationReport) -> str:
    """Render the per-case load status and run metadata."""
    lines: list[str] = []
    for result in report.results:
        lines.append(f"{result.state} {result.case_id} duration={result.duration:.2f}s")
        if result.note:
            lines.append(f"  Note: {result.note}")
        if result.error:
            lines.append(f"  Error: {result.error}")
        for diagnostic in result.diagnostics:
            lines.append(f"  Diagnostic: {diagnostic}")

    lines.extend(
        [
            "",
            "Summary:",
            f"  Loaded: {report.loaded}",
            f"  Error: {report.errored}",
            f"  Cases: {len(report.results)}",
            f"  Total duration: {report.total_duration:.2f}s",
            f"  Skill: {report.skill_id}",
            f"  Model: {report.model}",
            f"  Run root: {report.run_root}",
        ]
    )
    return "\n".join(lines)
