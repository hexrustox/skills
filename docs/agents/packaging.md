# Skill Packaging

From the repository root, package one skill or every discovered skill:

```sh
package-skill <name>
package-skill --all
```

Provide exactly one of `<name>` or `--all`. `--all` discovers immediate child directories of `src/` that contain `SKILL.md` in sorted order and ignores other entries. An empty selection prints `Packaged 0 skills` on stdout and exits 0 without creating `skills/`.

The command writes a self-contained `skills/<name>/` directory by recursively copying only the runtime skill from `src/<name>/`: `SKILL.md` and each existing optional runtime resource directory defined in `docs/agents/writing-skills.md` § Layout. `SPEC.md`, `tests/`, loose files, and unknown directories are never packaged.

```text
skills/
  <name>/
    SKILL.md
    references/   # copied recursively when present
```

Packaging checks only for `SKILL.md`, source and destination root availability, and path containment. It does not validate skill frontmatter, naming conventions, descriptions, or description-trigger and output-eval metadata.

Each package is staged in a sibling temporary directory and swapped into place, replacing an existing `skills/<name>/` directory or symlink wholesale without following the destination link. A staging failure leaves the previous package intact, and stale runtime entries disappear after a successful replacement. Under `--all`, each selected skill is packaged independently: a per-skill failure, including path containment, is reported on stderr without preventing later skills from being packaged. The command creates `skills/` when it packages a skill, reports successful packages on stdout, writes failures as `error:` lines on stderr, and exits 0 on success, 1 for staging or replacement failures (including any per-skill failure under `--all`), and 2 for invocation, root, or path-containment errors before packaging starts.

Because the package is a copy, edits to source runtime files do not appear in `skills/<name>/` until `package-skill` is rerun; rerun it after any runtime change, addition, removal, or rename. `skills/` is a committed distribution directory and is not hand-edited.

**Compatibility:** packages contain only real files and directories, so discovery and local-path installs—including `vercel-labs/skills` v1.12.2, which ignores symlinked skill folders and rejects links that leave the skill folder—need no symlink handling, and Git checkouts on Windows need no symlink support.
