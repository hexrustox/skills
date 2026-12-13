# tools

uv workspace for this repo's standard-library Python CLIs. Keep one `uv.lock` at this root; every package shares it. The dev shell exposes the CLIs; outside it, run `uv run <tool>` from the package directory. After changing a console entry point or package metadata, rerun `uv tool install --editable .` in that package directory.

## Verify

From this directory, run the workspace checks:

```sh
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

From each changed package directory, run its unit tests:

```sh
uv run python -m unittest discover -s tests -v
```

Done when the checks and every changed package's tests pass.

## Real smoke test

Run after changing probe setup, transcript parsing, or report logic. The unit suite uses a fake `opencode`; this test launches the real one, so it needs network access, a configured provider, and the default dev shell. Pass this session's model unless the user names one, as `provider/model[#variant]`.

From `description-trigger/`, the checked-in `smoke/demo-uppercase` skill is the fixture:

```sh
description-trigger validate smoke/demo-uppercase

description-trigger evaluate smoke/demo-uppercase \
  --model <provider/model[#variant]> \
  --keep
```

Exit 0 passes. On exit 1, inspect the mismatch: a model-behavior mismatch still passes the smoke test, while a probe or parser defect fails it. Exit 2 fails: the invocation, fixture, or OpenCode setup is invalid, or a probe is undecided. Done when the summary names the OpenCode version and requested model and you have inspected the kept positive and negative transcripts under `/tmp/skill-description-trigger/run-<random>/<case-id>`; remove that run directory afterward.
