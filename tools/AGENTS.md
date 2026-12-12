# tools

uv workspace for this repo's Python tooling. Keep one `uv.lock` at this root; every package shares it.

## Verify

Before finishing, run from this directory:

```sh
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

## Packages

Before changing a package, read its `AGENTS.md`. `description-trigger/AGENTS.md` covers install, run, unit tests, and the real smoke test. `skill-evaluation/AGENTS.md` covers install, run, unit tests, the real smoke test, validation, and evaluation.
