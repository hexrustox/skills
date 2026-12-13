"""Run the workspace test suites in parallel across worker processes."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
import unittest
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TOOLS_ROOT = Path(__file__).resolve().parent
RUN_PATTERN = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)


def package_directories(names: list[str]) -> list[Path]:
    """Return the requested package directories, or every package by default."""
    available = {
        path.name: path
        for path in TOOLS_ROOT.iterdir()
        if path.is_dir() and (path / "tests").is_dir()
    }
    if not names:
        return [available[name] for name in sorted(available)]
    missing = [name for name in names if name not in available]
    if missing:
        raise SystemExit(f"unknown package(s): {', '.join(missing)}")
    return [available[name] for name in names]


def worker_environment(package: Path) -> dict[str, str]:
    """Put the package's tests directory on the worker's import path."""
    tests = str(package / "tests")
    existing = os.environ.get("PYTHONPATH")
    path = tests if not existing else f"{tests}{os.pathsep}{existing}"
    return {**os.environ, "PYTHONPATH": path}


def iter_test_ids(suite: unittest.TestSuite) -> Iterator[str]:
    """Yield every test identifier in a suite."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from iter_test_ids(test)
        else:
            yield test.id()


def discover(package: Path) -> list[str]:
    """Return all test identifiers for one package."""
    tests = str(package / "tests")
    sys.path.insert(0, tests)
    try:
        suite = unittest.TestLoader().discover(tests)
        return sorted(iter_test_ids(suite))
    finally:
        sys.path.remove(tests)


def shard(identifiers: list[str], jobs: int) -> list[list[str]]:
    """Split test identifiers into balanced round-robin chunks."""
    size = min(jobs, max(len(identifiers), 1))
    chunks: list[list[str]] = [[] for _ in range(size)]
    for index, identifier in enumerate(identifiers):
        chunks[index % size].append(identifier)
    return [chunk for chunk in chunks if chunk]


def run_chunk(
    package: Path,
    chunk: list[str],
    *,
    verbose: bool,
) -> subprocess.CompletedProcess[str]:
    """Run one chunk of tests in a fresh interpreter."""
    command = [sys.executable, "-m", "unittest"]
    command.extend(["-v"] if verbose else ["-q", "-b"])
    command.extend(chunk)
    return subprocess.run(
        command,
        cwd=package,
        env=worker_environment(package),
        capture_output=True,
        text=True,
        check=False,
    )


def counted_tests(result: subprocess.CompletedProcess[str]) -> int:
    """Return how many tests one worker reported."""
    match = RUN_PATTERN.search(result.stdout + result.stderr)
    return int(match.group(1)) if match else 0


def list_mode(packages: list[str]) -> int:
    """Print every test identifier for the requested packages."""
    for package in package_directories(packages):
        for identifier in discover(package):
            print(identifier)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "packages",
        nargs="*",
        metavar="package",
        help="package directory names to test (default: all of them)",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=min(8, os.cpu_count() or 1),
        help="maximum worker processes (default: %(default)s)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="show each worker's full unittest output",
    )
    parser.add_argument("--list", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.list:
        return list_mode(args.packages)
    if args.jobs < 1:
        parser.error("--jobs must be greater than zero")

    packages = package_directories(args.packages)
    identifiers: list[tuple[Path, str]] = []
    for package in packages:
        listed = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--list", package.name],
            cwd=TOOLS_ROOT,
            env=worker_environment(package),
            capture_output=True,
            text=True,
            check=False,
        )
        if listed.returncode != 0:
            sys.stderr.write(listed.stderr)
            return listed.returncode
        identifiers.extend(
            (package, identifier) for identifier in listed.stdout.split()
        )
    if not identifiers:
        raise SystemExit("no tests discovered")

    tasks: list[tuple[Path, list[str]]] = []
    by_package: dict[Path, list[str]] = {}
    for package, identifier in sorted(identifiers, key=lambda item: item[1]):
        by_package.setdefault(package, []).append(identifier)
    for package, package_ids in by_package.items():
        tasks.extend((package, chunk) for chunk in shard(package_ids, args.jobs))

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=min(args.jobs, len(tasks))) as executor:
        results = list(
            executor.map(
                lambda task: run_chunk(task[0], task[1], verbose=args.verbose),
                tasks,
            )
        )
    elapsed = time.perf_counter() - started

    failures = [result for result in results if result.returncode != 0]
    for result in results if args.verbose else failures:
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)

    total = sum(counted_tests(result) for result in results)
    print("-" * 70)
    if failures:
        print(f"FAILED in {elapsed:.2f}s ({total} tests)")
        return 1
    print(f"\nRan {total} tests in {elapsed:.2f}s\n\nOK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
