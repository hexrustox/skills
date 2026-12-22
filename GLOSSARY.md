# Skills Library

Skills authored in this repository and the workflows that test them.

## Language

**runtime skill**:
The distributable part of a skill: its `SKILL.md` manifest and any existing runtime resource directories (`references/`, `scripts/`, `assets/`, `agents/`), excluding the authoring contract, evaluation cases, loose files, and unknown directories.
_Avoid_: runtime files, skill payload

**packaged skill**:
The distributable form of a **runtime skill** under `skills/<name>/`, produced by the repository packaging command and kept in sync with its source runtime entries.
_Avoid_: distribution copy, built skill

**description-trigger**:
The run of the `description-trigger` command.
_Avoid_: description evaluation, description testing

**competitor**:
A skill advertised beside the target, defined only by name and description, whose loading is diagnostic.
_Avoid_: distractor skill, rival skill

**output-eval**:
The run of the `output-eval` command.
_Avoid_: output evaluation, output eval, skill output evaluation

**OpenCode adapter**:
The shared workspace module that prepares and runs **role**s, probes its installed version, reads **OpenCode transcript**s, writes run-directory role configuration, and composes **permission profile**s for the skill-testing tools.
_Avoid_: OpenCode runner

**OpenCode transcript**:
The JSON event stream OpenCode writes to stdout during a run.

**OpenCode run outcome**:
What the **OpenCode adapter** observed from one captured run and target skill: one closed target-call result (error, completed, incomplete, or absent), independent timeout and exit status, other skill calls, run-level errors, malformed input, and final output. It decides neither whether the skill loaded nor whether it triggered.
_Avoid_: run result, transcript verdict

**role**:
The tool-side slot a skill-testing tool declares: its working directory, **permission profile**, and agent identity and description.
_Avoid_: agent, agent configuration

**role run**:
One execution of a **role** with a prompt, model, timeout, and standalone setting, plus its captured outcome.
_Avoid_: agent run, process run

**permission profile**:
The composed policy for one OpenCode role, owning both its effective access and its OpenCode permission representation.
_Avoid_: permission rules, rule list

**workspace**:
The per-case mutable area holding the case's fixture files and any files the target role creates or edits.
_Avoid_: working folder, target folder, sandbox

**original workspace**:
The read-only pre-target fixture state of a **workspace**, kept for the grader and feedback roles to compare the produced result against.
_Avoid_: baseline, fixture copy, initial workspace, snapshot
