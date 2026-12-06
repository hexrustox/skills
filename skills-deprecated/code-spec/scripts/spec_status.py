"""Check code-spec fingerprints, or write them after a review.

A code spec lives under docs/specs/ and declares the code it describes:

    ---
    covers:
      - src/checkout/**
      - src/shared/money.ts
    verified: sha256:...
    ---

`covers` is a block list of git pathspecs. `verified` is a SHA-256 over the
sorted repo-relative paths and contents of every file the pathspecs match. The
fingerprint proves the covered files have not changed since the last review. It
does not prove the prose is correct; that is the reviewer's job.

Usage:
    python3 spec_status.py [--json] [SPEC ...]
    python3 spec_status.py --write SPEC [SPEC ...]
    python3 spec_status.py --root /path/to/repo
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

SPEC_DIR = "docs/specs"
VERIFIED_RE = re.compile(r"^[ \t]*verified:[ \t]*(?P<value>.*?)[ \t]*$")
COVER_RE = re.compile(r"^[ \t]*-[ \t]+(?P<value>.*?)[ \t]*$")


class StatusError(Exception):
    """An environment or usage problem that stops the run."""


@dataclass
class Spec:
    path: Path
    covers: list[str] = field(default_factory=list)
    verified: str | None = None
    verified_line: int | None = None
    close_line: int | None = None
    error: str | None = None


@dataclass
class Result:
    spec: str
    status: str
    files: int = 0
    stored: str | None = None
    current: str | None = None
    detail: str | None = None
    written: bool = False
    deleted: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "spec": self.spec,
            "status": self.status,
            "files": self.files,
            "stored": self.stored,
            "current": self.current,
            "detail": self.detail,
            "written": self.written,
            "deleted": self.deleted,
        }


def run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise StatusError("git is not installed or not on PATH") from exc


def resolve_root(explicit: str | None) -> Path:
    if explicit is not None:
        root = Path(explicit).expanduser().resolve()
        if not root.is_dir():
            raise StatusError(f"root is not a directory: {root}")
        return root
    proc = run_git(Path.cwd(), "rev-parse", "--show-toplevel")
    if proc.returncode != 0:
        message = proc.stderr.strip() or "not inside a git work tree"
        raise StatusError(f"{message}; pass --root")
    return Path(proc.stdout.strip()).resolve()


def normalize_spec_path(root: Path, value: str) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    if candidate.is_symlink():
        raise StatusError(f"spec must not be a symlink: {value}")
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise StatusError(f"spec is outside the repository: {value}") from exc
    spec_dir = (root / SPEC_DIR).resolve()
    if not resolved.is_relative_to(spec_dir):
        raise StatusError(f"spec must live under {SPEC_DIR}/: {value}")
    if relative.suffix.lower() != ".md":
        raise StatusError(f"spec must be a Markdown file: {value}")
    return relative


def discover(root: Path) -> list[Path]:
    spec_dir = root / SPEC_DIR
    if not spec_dir.is_dir():
        return []
    specs: list[Path] = []
    for path in sorted(spec_dir.rglob("*.md")):
        relative = path.relative_to(spec_dir)
        if (
            path.is_symlink()
            or not path.is_file()
            or path.name.lower() == "readme.md"
            or any(part.startswith(".") for part in relative.parts)
            or not path.resolve().is_relative_to(spec_dir.resolve())
        ):
            continue
        specs.append(path.relative_to(root))
    return specs


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_spec(root: Path, path: Path) -> Spec:
    spec = Spec(path=path)
    try:
        lines = (root / path).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        spec.error = f"cannot read: {exc}"
        return spec
    if not lines or lines[0].strip() != "---":
        spec.error = "missing frontmatter (the file must start with ---)"
        return spec
    close = next(
        (index for index in range(1, len(lines)) if lines[index].strip() == "---"),
        None,
    )
    if close is None:
        spec.error = "unterminated frontmatter (missing closing ---)"
        return spec
    spec.close_line = close
    in_covers = False
    for index in range(1, close):
        line = lines[index]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        verified = VERIFIED_RE.match(line)
        if verified is not None and not line.lstrip().startswith("-"):
            spec.verified = unquote(verified.group("value")) or None
            spec.verified_line = index
            in_covers = False
            continue
        if stripped == "covers:":
            in_covers = True
            continue
        if stripped.startswith("covers:"):
            spec.error = "covers must be a block list, one '- path' per line"
            return spec
        if in_covers:
            cover = COVER_RE.match(line)
            if cover is not None:
                value = unquote(cover.group("value"))
                if not value:
                    spec.error = "covers contains an empty entry"
                    return spec
                spec.covers.append(value)
                continue
            in_covers = False
    if not spec.covers:
        spec.error = "covers is missing or empty"
    elif spec.verified is not None and not spec.verified.startswith("sha256:"):
        spec.error = (
            f"unsupported verified value {spec.verified!r}; expected sha256:<hex>"
        )
    return spec


def covered_files(root: Path, covers: list[str]) -> list[str]:
    proc = run_git(
        root,
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        "--full-name",
        "--",
        *covers,
    )
    if proc.returncode != 0:
        message = proc.stderr.strip() or "git ls-files failed"
        raise StatusError(message)
    prefix = f"{SPEC_DIR}/"
    return sorted(
        {
            item
            for item in proc.stdout.split("\0")
            if item and not item.startswith(prefix)
        }
    )


def fingerprint(root: Path, files: list[str]) -> str:
    digest = hashlib.sha256()
    for relative in files:
        path = root / relative
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        try:
            if path.is_symlink():
                digest.update(b"symlink:")
                digest.update(os.readlink(path).encode("utf-8"))
            elif path.is_dir():
                digest.update(b"gitlink")
            else:
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
        except OSError as exc:
            raise StatusError(f"cannot read {relative}: {exc}") from exc
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


def check_spec(root: Path, spec: Spec) -> Result:
    if spec.error is not None:
        return Result(
            str(spec.path), "malformed", stored=spec.verified, detail=spec.error
        )
    files = covered_files(root, spec.covers)
    if not files:
        return Result(
            str(spec.path),
            "empty",
            stored=spec.verified,
            detail="covers matched no files",
        )
    deleted = [
        name
        for name in files
        if not (root / name).exists() and not (root / name).is_symlink()
    ]
    present = [name for name in files if name not in deleted]
    if not present:
        return Result(
            str(spec.path),
            "empty",
            stored=spec.verified,
            detail="covers matched only deleted files",
            deleted=deleted,
        )
    current = fingerprint(root, present)
    if spec.verified is None or spec.verified == "sha256:pending":
        status = "unverified"
    elif spec.verified == current:
        status = "ok"
    else:
        status = "stale"
    return Result(
        str(spec.path),
        status,
        files=len(present),
        stored=spec.verified,
        current=current,
        detail=f"deleted: {', '.join(deleted)}" if deleted else None,
        deleted=deleted,
    )


def write_spec(root: Path, spec: Spec, result: Result) -> Result:
    if result.status in {"malformed", "empty", "ok"}:
        return result
    if result.current is None:
        raise StatusError(f"no fingerprint to write for {spec.path}")
    absolute = root / spec.path
    try:
        text = absolute.read_text(encoding="utf-8")
    except OSError as exc:
        raise StatusError(f"cannot read {spec.path}: {exc}") from exc
    lines = text.splitlines(keepends=True)
    if spec.close_line is None or spec.close_line >= len(lines):
        raise StatusError(f"frontmatter is not closed: {spec.path}")
    if spec.verified_line is not None:
        newline = "\r\n" if lines[spec.verified_line].endswith("\r\n") else "\n"
    else:
        newline = "\r\n" if lines[spec.close_line].endswith("\r\n") else "\n"
    replacement = f"verified: {result.current}{newline}"
    if spec.verified_line is not None:
        lines[spec.verified_line] = replacement
    else:
        lines.insert(spec.close_line, replacement)
    temporary = absolute.with_name(f".{absolute.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as handle:
            handle.write("".join(lines))
        os.replace(temporary, absolute)
    except OSError as exc:
        raise StatusError(f"cannot write {spec.path}: {exc}") from exc
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return Result(
        str(spec.path),
        "written",
        files=result.files,
        stored=result.current,
        current=result.current,
        detail=result.detail,
        written=True,
        deleted=result.deleted,
    )


def short_hash(value: str | None) -> str:
    if value is None:
        return "none"
    if value.startswith("sha256:") and len(value) > 15:
        return f"sha256:{value[7:15]}…"
    return value


def print_result(result: Result) -> None:
    suffix = "" if result.files == 1 else "s"
    count = f" ({result.files} file{suffix})" if result.files else ""
    line = f"{result.status:<10} {result.spec}{count}"
    if result.status == "stale":
        line += f"  {short_hash(result.stored)} != {short_hash(result.current)}"
    elif result.status == "unverified":
        line += "  run --write after reviewing the code"
    elif result.status == "empty":
        line += f"  {result.detail or 'covers matched no files'}"
    elif result.status == "malformed":
        line += f"  {result.detail}"
    elif result.status == "written":
        line += f"  {short_hash(result.current)}"
    if result.detail and result.status in {"ok", "stale", "unverified", "written"}:
        line += f"  {result.detail}"
    print(line)


def print_summary(results: list[Result], *, write: bool) -> None:
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    parts = ", ".join(f"{count} {status}" for status, count in sorted(counts.items()))
    wrote = write and any(result.status == "written" for result in results)
    verb = "Wrote" if wrote else "Checked"
    suffix = "" if len(results) == 1 else "s"
    print(f"\n{verb} {len(results)} spec{suffix}: {parts}.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check or write code-spec fingerprints.",
        epilog="Run from the repository root, or pass --root.",
    )
    parser.add_argument(
        "specs",
        nargs="*",
        help="Spec files to check (default: every Markdown file under docs/specs/)",
    )
    parser.add_argument(
        "--root",
        help="Repository root (default: the git top level of the current directory)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Recompute and write the verified fingerprint after reviewing the code",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        root = resolve_root(args.root)
        if args.specs:
            paths = [normalize_spec_path(root, value) for value in args.specs]
        else:
            paths = discover(root)
        if not paths:
            if args.json:
                print("[]")
            else:
                print(f"No code specs found under {SPEC_DIR}/.")
            return 0
        results: list[Result] = []
        for path in paths:
            spec = parse_spec(root, path)
            result = check_spec(root, spec)
            if args.write:
                result = write_spec(root, spec, result)
            results.append(result)
        if args.json:
            print(json.dumps([result.as_dict() for result in results], indent=2))
        else:
            for result in results:
                print_result(result)
            print_summary(results, write=args.write)
        return 0 if all(r.status in {"ok", "written"} for r in results) else 1
    except StatusError as exc:
        print(f"spec_status: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
