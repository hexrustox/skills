# Skill Packaging

From the repository root, package one skill or every discovered skill:

```sh
package-skill <name>
package-skill --all
```

Provide exactly one of `<name>` or `--all`. `--all` discovers immediate child directories of `src/` that contain `SKILL.md` in sorted order and ignores other entries. An empty selection prints `Packaged 0 skills` on stdout and exits 0 without creating `skills/`.

The command writes a real `skills/<name>/` directory whose relative symlinks expose only the runtime skill from `src/<name>/`: `SKILL.md` and each existing optional runtime resource defined in `docs/agents/writing-skills.md` § Layout. `SPEC.md`, `tests/`, loose files, and unknown directories are never packaged.

```text
skills/
  <name>/
    SKILL.md -> ../../src/<name>/SKILL.md
    references -> ../../src/<name>/references   # when present
```

Packaging checks only for `SKILL.md`, source and destination root availability, and path containment. It does not validate skill frontmatter, naming conventions, descriptions, or description-trigger and output-eval metadata.

Each package is staged in a sibling temporary directory and swapped into place, replacing an existing `skills/<name>/` directory or symlink wholesale without following the destination link. A staging failure leaves the previous package intact, and stale links disappear after a successful replacement. Under `--all`, each selected skill is packaged independently: a per-skill failure, including path containment, is reported on stderr without preventing later skills from being packaged. The command creates `skills/` when it packages a skill, reports successful packages on stdout, writes failures as `error:` lines on stderr, and exits 0 on success, 1 for staging or replacement failures (including any per-skill failure under `--all`), and 2 for invocation, root, or path-containment errors before packaging starts.

Because the package links to source runtime entries, edits inside an already-linked runtime directory appear through the package immediately. Adding, removing, or renaming `SKILL.md` or a top-level runtime entry requires rerunning `package-skill`; otherwise the package is incomplete or contains a broken link. `skills/` is a committed distribution directory and is not hand-edited.

**Compatibility:** as of `vercel-labs/skills` v1.12.2, discovery ignores symlinked skill folders, so `skills/<name>/` must remain a real directory. Installing from a cloned repository on POSIX follows these in-repository links, but local-path installs reject links that leave the skill folder, and Windows checkouts of Git symlinks are unreliable.
