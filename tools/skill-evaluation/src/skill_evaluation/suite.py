"""Load and validate one skill's evaluation suite."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SKILL_FILE = "SKILL.md"
SPEC_FILE = "SPEC.md"
TESTS_DIR = "tests"
EVAL_FILE = "eval.json"
ASSERTION_FILE = "assertion.json"
FIXTURE_DIR = "files"
CASE_ENTRIES = frozenset({EVAL_FILE, ASSERTION_FILE, FIXTURE_DIR})
EVAL_FIELDS = frozenset({"prompt", "files"})
KEBAB_CASE_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED_DESTINATIONS = frozenset(
    {"opencode.json", "opencode.jsonc", "AGENTS.md", "CLAUDE.md"}
)
RESERVED_DIRECTORY = ".opencode"


class SuiteError(Exception):
    """Raised when a skill's evaluation suite is missing or invalid."""


class _DuplicateKeyError(Exception):
    def __init__(self, key: str) -> None:
        self.key = key


class _InvalidConstantError(Exception):
    def __init__(self, value: str) -> None:
        self.value = value


@dataclass(frozen=True)
class Fixture:
    """One source fixture and the workspace destination it maps to."""

    source: str
    destination: str


@dataclass(frozen=True)
class Assertion:
    """One named, observable claim about the produced result."""

    name: str
    claim: str


@dataclass(frozen=True)
class EvalCase:
    """One prompt, its fixtures, and its observable assertions."""

    identifier: str
    path: Path
    prompt: str
    fixtures: tuple[Fixture, ...]
    assertions: tuple[Assertion, ...]

    @property
    def assertion_count(self) -> int:
        return len(self.assertions)


@dataclass(frozen=True)
class EvalSuite:
    """The validated evaluation suite for one skill."""

    skill_id: str
    skill_dir: Path
    cases_dir: Path
    cases: tuple[EvalCase, ...]

    @property
    def case_count(self) -> int:
        return len(self.cases)

    @property
    def assertion_count(self) -> int:
        return sum(case.assertion_count for case in self.cases)

    @property
    def fixture_count(self) -> int:
        return sum(len(case.fixtures) for case in self.cases)


def load_suite(
    skill_dir: Path,
    cases_dir: Path | None = None,
    *,
    require_spec: bool = True,
) -> EvalSuite:
    """Read and validate one skill's eval cases.

    ``cases_dir`` overrides the default ``tests`` directory beside the skill.
    Evaluation preflight passes ``require_spec=False`` because the SPEC is an
    authoring contract, not a runtime resource.
    """
    skill = skill_dir.expanduser().resolve()
    if not skill.is_dir():
        raise SuiteError(f"skill directory not found: {skill}")
    _require_skill_file(skill, SKILL_FILE)
    if require_spec:
        _require_skill_file(skill, SPEC_FILE)

    explicit_cases = cases_dir is not None
    cases_root = (
        cases_dir.expanduser().resolve() if cases_dir is not None else skill / TESTS_DIR
    )
    label = "cases directory" if explicit_cases else TESTS_DIR
    if cases_root.exists() and not cases_root.is_dir():
        raise SuiteError(f"{label} must be a directory: {cases_root}")
    if cases_root.is_symlink():
        raise SuiteError(f"{label} must not be a symlink: {cases_root}")
    case_directories = (
        sorted(
            (entry for entry in cases_root.iterdir() if entry.is_dir()),
            key=lambda entry: entry.name,
        )
        if cases_root.is_dir()
        else []
    )
    if not case_directories:
        message = f"no eval cases under {cases_root}"
        if not explicit_cases:
            message += " (pass --cases PATH to use a different location)"
        raise SuiteError(message)

    cases = tuple(_load_case(case) for case in case_directories)
    return EvalSuite(
        skill_id=skill.name,
        skill_dir=skill,
        cases_dir=cases_root,
        cases=cases,
    )


def _require_skill_file(skill: Path, name: str) -> None:
    if not (skill / name).is_file():
        raise SuiteError(f"skill has no {name}: {skill}")


def _load_case(path: Path) -> EvalCase:
    if path.is_symlink():
        raise SuiteError(f"case directory must not be a symlink: {path}")

    identifier = path.name
    if not KEBAB_CASE_PATTERN.fullmatch(identifier):
        raise SuiteError(
            f"case directory name {identifier!r} is not lowercase kebab-case: {path}"
        )

    for entry in sorted(path.iterdir(), key=lambda child: child.name):
        if entry.name not in CASE_ENTRIES:
            raise SuiteError(f"case {identifier!r} has unknown file: {entry.name}")

    eval_path = path / EVAL_FILE
    assertion_path = path / ASSERTION_FILE
    _require_case_file(eval_path, EVAL_FILE, identifier)
    _require_case_file(assertion_path, ASSERTION_FILE, identifier)

    fixtures_dir = _fixtures_directory(path, identifier)
    prompt, file_map = _read_eval(eval_path, identifier)
    fixtures = _read_fixtures(file_map, fixtures_dir, identifier)
    assertions = _read_assertions(assertion_path, identifier)
    return EvalCase(
        identifier=identifier,
        path=path,
        prompt=prompt,
        fixtures=fixtures,
        assertions=assertions,
    )


def _require_case_file(path: Path, name: str, identifier: str) -> None:
    if path.is_symlink():
        raise SuiteError(f"case {identifier!r} {name} must not be a symlink: {path}")
    if not path.is_file():
        raise SuiteError(f"case {identifier!r} is missing {name}")


def _fixtures_directory(case: Path, identifier: str) -> Path | None:
    path = case / FIXTURE_DIR
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_dir():
        raise SuiteError(
            f"case {identifier!r} {FIXTURE_DIR} must be a directory: {path}"
        )
    return path


def _read_eval(path: Path, identifier: str) -> tuple[str, dict[str, Any]]:
    document = _read_json(path, identifier)
    if not isinstance(document, dict):
        raise SuiteError(f"case {identifier!r} {EVAL_FILE} must contain a JSON object")

    missing = EVAL_FIELDS - document.keys()
    unknown = document.keys() - EVAL_FIELDS
    if missing:
        fields = ", ".join(sorted(missing))
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} is missing field(s): {fields}"
        )
    if unknown:
        fields = ", ".join(sorted(unknown))
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} has unknown field(s): {fields}"
        )

    prompt = document["prompt"]
    if not isinstance(prompt, str):
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} field 'prompt' must be a string"
        )
    if not prompt.strip():
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} field 'prompt' must not be empty"
        )

    file_map = document["files"]
    if not isinstance(file_map, dict):
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} field 'files' must be an object"
        )
    return prompt, file_map


def _read_fixtures(
    file_map: dict[str, Any],
    fixtures_dir: Path | None,
    identifier: str,
) -> tuple[Fixture, ...]:
    fixtures: list[Fixture] = []
    destinations: set[str] = set()
    for source, destination in file_map.items():
        _require_relative_path(source, identifier, "source")
        if not isinstance(destination, str):
            raise SuiteError(
                f"case {identifier!r} {EVAL_FILE} files destination for "
                f"{source!r} must be a string"
            )
        _require_relative_path(destination, identifier, "destination")
        if _is_reserved_destination(destination):
            raise SuiteError(
                f"case {identifier!r} fixture destination is reserved: {destination}"
            )
        _require_distinct_destination(destination, destinations, identifier)
        _require_source_file(source, fixtures_dir, identifier)
        destinations.add(destination)
        fixtures.append(Fixture(source=source, destination=destination))
    return tuple(fixtures)


def _require_relative_path(value: str, identifier: str, kind: str) -> None:
    if "\0" in value:
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} fixture {kind} {value!r} must not "
            "contain a NUL byte"
        )
    canonical = bool(value) and not value.startswith("/")
    if canonical:
        canonical = all(part not in {"", ".", ".."} for part in value.split("/"))
    if not canonical:
        raise SuiteError(
            f"case {identifier!r} {EVAL_FILE} fixture {kind} {value!r} must be a "
            "canonical relative path without '.', '..', or empty segments"
        )


def _is_reserved_destination(destination: str) -> bool:
    if destination in RESERVED_DESTINATIONS:
        return True
    return destination == RESERVED_DIRECTORY or destination.startswith(
        f"{RESERVED_DIRECTORY}/"
    )


def _require_distinct_destination(
    destination: str,
    destinations: set[str],
    identifier: str,
) -> None:
    for existing in destinations:
        if (
            destination == existing
            or _is_prefix(destination, existing)
            or (_is_prefix(existing, destination))
        ):
            raise SuiteError(
                f"case {identifier!r} fixture destinations collide: "
                f"{existing!r} and {destination!r}"
            )


def _is_prefix(parent: str, child: str) -> bool:
    return child.startswith(f"{parent}/")


def _require_source_file(
    source: str,
    fixtures_dir: Path | None,
    identifier: str,
) -> None:
    relative = f"{FIXTURE_DIR}/{source}"
    if fixtures_dir is None:
        raise SuiteError(f"case {identifier!r} fixture source not found: {relative}")

    current = fixtures_dir
    for part in source.split("/"):
        current = current / part
        if current.is_symlink():
            raise SuiteError(
                f"case {identifier!r} fixture source is a symlink: {relative}"
            )
    if not current.exists():
        raise SuiteError(f"case {identifier!r} fixture source not found: {relative}")
    if not current.is_file():
        raise SuiteError(
            f"case {identifier!r} fixture source is not a regular file: {relative}"
        )


def _read_assertions(path: Path, identifier: str) -> tuple[Assertion, ...]:
    document = _read_json(path, identifier)
    if not isinstance(document, dict):
        raise SuiteError(
            f"case {identifier!r} {ASSERTION_FILE} must contain a JSON object"
        )
    if not document:
        raise SuiteError(
            f"case {identifier!r} {ASSERTION_FILE} must have at least one assertion"
        )

    assertions: list[Assertion] = []
    for name, claim in document.items():
        if not KEBAB_CASE_PATTERN.fullmatch(name):
            raise SuiteError(
                f"case {identifier!r} assertion name {name!r} is not "
                "lowercase kebab-case"
            )
        if not isinstance(claim, str):
            raise SuiteError(f"case {identifier!r} assertion {name!r} must be a string")
        if not claim.strip():
            raise SuiteError(
                f"case {identifier!r} assertion {name!r} must not be empty"
            )
        assertions.append(Assertion(name=name, claim=claim))
    return tuple(assertions)


def _read_json(path: Path, identifier: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise SuiteError(
            f"case {identifier!r} {path.name} is not valid UTF-8: {path}"
        ) from error
    except OSError as error:
        raise SuiteError(
            f"case {identifier!r} could not read {path.name} {path}: {error}"
        ) from error

    try:
        return json.loads(
            text,
            object_pairs_hook=_object_without_duplicates,
            parse_constant=_reject_constant,
        )
    except _DuplicateKeyError as error:
        raise SuiteError(
            f"case {identifier!r} {path.name} has duplicate key {error.key!r}: {path}"
        ) from error
    except _InvalidConstantError as error:
        raise SuiteError(
            f"case {identifier!r} {path.name} is invalid JSON: "
            f"{error.value} is not allowed: {path}"
        ) from error
    except json.JSONDecodeError as error:
        raise SuiteError(
            f"case {identifier!r} {path.name} is invalid JSON: {error}"
        ) from error


def _reject_constant(value: str) -> Any:
    raise _InvalidConstantError(value)


def _object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result
