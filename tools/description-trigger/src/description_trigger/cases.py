"""Load and validate description-trigger case files."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CASE_FILE_NAME = "description-trigger.json"
CASE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
TOP_LEVEL_FIELDS = frozenset({"competitors", "cases"})
CASE_FIELDS = frozenset({"prompt", "expect", "available"})
MIN_POSITIVE = 3
MIN_NEGATIVE = 3


class CaseFileError(Exception):
    """Raised when a case file is missing or invalid."""


class _DuplicateKeyError(Exception):
    def __init__(self, key: str) -> None:
        self.key = key


@dataclass(frozen=True)
class Competitor:
    """One synthetic skill advertised beside the target."""

    identifier: str
    description: str


@dataclass(frozen=True)
class Case:
    """One prompt, the trigger outcome it expects, and selected competitors."""

    identifier: str
    prompt: str
    expected_trigger: bool
    available: tuple[str, ...]


@dataclass(frozen=True)
class CaseSet:
    """The validated competitor catalogue and cases for one skill."""

    skill_id: str
    path: Path
    competitors: tuple[Competitor, ...]
    cases: tuple[Case, ...]

    @property
    def positive_count(self) -> int:
        return _counts(self.cases)[0]

    @property
    def negative_count(self) -> int:
        return _counts(self.cases)[1]


def resolve_case_path(skill_dir: Path, cases_path: Path | None) -> Path:
    """Return the explicit case path or the skill's colocated default."""
    if cases_path is not None:
        return cases_path.expanduser().resolve()
    skill = skill_dir.expanduser().resolve()
    return skill / "tests" / CASE_FILE_NAME


def load_case_set(
    skill_dir: Path,
    cases_path: Path | None,
    *,
    require_coverage: bool = True,
) -> CaseSet:
    """Read and validate one skill's case file.

    Evaluation passes ``require_coverage=False`` because the coverage minimums
    are an authoring contract. The case schema and ID rules still apply so every
    case can be run as a probe.
    """
    skill = skill_dir.expanduser().resolve()
    path = resolve_case_path(skill, cases_path)
    if not path.is_file():
        message = f"case file not found: {path}"
        if cases_path is None:
            message += " (pass --cases PATH to use a different location)"
        raise CaseFileError(message)

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise CaseFileError(f"case file is not valid UTF-8: {path}") from error
    except OSError as error:
        raise CaseFileError(f"could not read case file {path}: {error}") from error

    try:
        document = json.loads(text, object_pairs_hook=_object_without_duplicates)
    except _DuplicateKeyError as error:
        raise CaseFileError(f"duplicate key {error.key!r} in {path}") from error
    except json.JSONDecodeError as error:
        raise CaseFileError(f"invalid JSON in {path}: {error}") from error

    competitors, cases = _validate_document(
        document,
        skill_id=skill.name,
        require_coverage=require_coverage,
    )
    return CaseSet(
        skill_id=skill.name,
        path=path,
        competitors=competitors,
        cases=cases,
    )


def _object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result


def _validate_document(
    document: Any,
    *,
    skill_id: str,
    require_coverage: bool,
) -> tuple[tuple[Competitor, ...], tuple[Case, ...]]:
    if not isinstance(document, dict):
        raise CaseFileError(
            "case file must contain a JSON object with competitors and cases"
        )
    _require_fields(document, "case file", TOP_LEVEL_FIELDS)

    competitors = _validate_competitors(document["competitors"], skill_id)
    cases = _validate_cases(document["cases"], skill_id, competitors)
    referenced = {name for case in cases for name in case.available}
    unused = sorted(name for name in competitors if name not in referenced)
    if unused:
        names = ", ".join(unused)
        raise CaseFileError(f"unused competitor definition(s): {names}")

    if require_coverage:
        positive, negative = _counts(cases)
        _require_minimum(MIN_POSITIVE, positive, "expect: true")
        _require_minimum(MIN_NEGATIVE, negative, "expect: false")
    return tuple(competitors.values()), cases


def _require_fields(
    raw_object: dict[str, Any],
    label: str,
    fields: frozenset[str],
) -> None:
    missing = fields - raw_object.keys()
    if missing:
        names = ", ".join(sorted(missing))
        raise CaseFileError(f"{label} is missing field(s): {names}")
    unknown = raw_object.keys() - fields
    if unknown:
        names = ", ".join(sorted(unknown))
        raise CaseFileError(f"{label} has unknown field(s): {names}")


def _validate_competitors(
    raw_competitors: Any,
    skill_id: str,
) -> dict[str, Competitor]:
    if not isinstance(raw_competitors, dict):
        raise CaseFileError(
            "competitors must be an object mapping competitor names to descriptions"
        )
    competitors: dict[str, Competitor] = {}
    for identifier, description in raw_competitors.items():
        if not CASE_ID_PATTERN.fullmatch(identifier):
            raise CaseFileError(
                f"competitor name {identifier!r} is not lowercase kebab-case"
            )
        if identifier == skill_id:
            raise CaseFileError(
                f"competitor name {identifier!r} must not match the target skill name"
            )
        if not isinstance(description, str):
            raise CaseFileError(
                f"competitor {identifier!r} description must be a string"
            )
        if not description.strip():
            raise CaseFileError(
                f"competitor {identifier!r} description must not be empty"
            )
        competitors[identifier] = Competitor(identifier, description)
    return competitors


def _validate_cases(
    raw_cases: Any,
    skill_id: str,
    competitors: dict[str, Competitor],
) -> tuple[Case, ...]:
    if not isinstance(raw_cases, dict):
        raise CaseFileError("cases must be an object keyed by case ID")

    cases: list[Case] = []
    for identifier, raw_case in raw_cases.items():
        if not CASE_ID_PATTERN.fullmatch(identifier):
            raise CaseFileError(f"case ID {identifier!r} is not lowercase kebab-case")
        if not isinstance(raw_case, dict):
            raise CaseFileError(f"case {identifier!r} must be an object")
        _require_fields(raw_case, f"case {identifier!r}", CASE_FIELDS)

        prompt = raw_case["prompt"]
        if not isinstance(prompt, str):
            raise CaseFileError(f"case {identifier!r} prompt must be a string")
        if not prompt.strip():
            raise CaseFileError(f"case {identifier!r} prompt must not be empty")

        expected_trigger = raw_case["expect"]
        if not isinstance(expected_trigger, bool):
            raise CaseFileError(f"case {identifier!r} expect must be a JSON boolean")

        available = _validate_available(
            identifier,
            raw_case["available"],
            skill_id,
            competitors,
        )
        cases.append(
            Case(
                identifier=identifier,
                prompt=prompt,
                expected_trigger=expected_trigger,
                available=available,
            )
        )

    if not cases:
        raise CaseFileError("case file has no cases")
    return tuple(cases)


def _validate_available(
    identifier: str,
    raw_available: Any,
    skill_id: str,
    competitors: dict[str, Competitor],
) -> tuple[str, ...]:
    if not isinstance(raw_available, list):
        raise CaseFileError(
            f"case {identifier!r} available must be an array of competitor names"
        )
    if not raw_available:
        raise CaseFileError(f"case {identifier!r} available must not be empty")

    seen: set[str] = set()
    for name in raw_available:
        if not isinstance(name, str):
            raise CaseFileError(
                f"case {identifier!r} available entries must be strings"
            )
        if name in seen:
            raise CaseFileError(
                f"case {identifier!r} available contains duplicate competitor {name!r}"
            )
        seen.add(name)
        if name == skill_id:
            raise CaseFileError(
                f"case {identifier!r} available must not name the target skill {name!r}"
            )
        if name not in competitors:
            raise CaseFileError(
                f"case {identifier!r} available references unknown competitor {name!r}"
            )
    return tuple(raw_available)


def _counts(cases: tuple[Case, ...]) -> tuple[int, int]:
    positive = sum(case.expected_trigger for case in cases)
    return positive, len(cases) - positive


def _require_minimum(minimum: int, found: int, expected_trigger: str) -> None:
    if found < minimum:
        raise CaseFileError(
            f"need at least {minimum} cases with {expected_trigger}; found {found}"
        )
