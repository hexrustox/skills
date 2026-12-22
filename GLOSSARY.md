# Skills Library

Skills authored in this repository and the workflows that test them.

## Language

**runtime skill**:
The distributable part of a skill: its `SKILL.md` manifest and any existing runtime resource directories (`references/`, `scripts/`, `assets/`, `agents/`), excluding `SPEC.md`, **case**s, loose files, and unknown directories.
_Avoid_: runtime files, skill payload

**packaged skill**:
The distributable form of a **runtime skill** under `skills/<name>/`, produced by the `package-skill` command and kept in sync with its source runtime entries.
_Avoid_: distribution copy, built skill

**skill-testing tool**:
A tool in this repository that evaluates a skill through the **OpenCode adapter**: **description-trigger** or **output-eval**.
_Avoid_: test harness, skill evaluator

**description-trigger**:
One invocation of the `description-trigger` command.
_Avoid_: description evaluation, description testing

**output-eval**:
One invocation of the `output-eval` command.
_Avoid_: output evaluation, output eval, skill output evaluation

**target skill**:
The skill a **skill-testing tool** evaluates.
_Avoid_: candidate skill, subject skill

**competitor**:
A skill advertised beside the **target skill** in a **description-trigger** **probe**, defined only by name and description, whose loading is diagnostic.
_Avoid_: distractor skill, rival skill

**probe**:
One isolated OpenCode project prepared for a **description-trigger** **case** **repeat**, holding the **target skill**, the case's **competitor**s, and a probe **role**.
_Avoid_: test environment, sandbox

**case**:
One authored scenario for one skill: a **description-trigger** case with a prompt, expected trigger, and **competitor** selection, or an **output-eval** case with a prompt, fixtures, and **assertion**s.
_Avoid_: test case, prompt case

**repeat**:
One independent execution of a **case** in its own run directory.
_Avoid_: trial, iteration

**run root**:
The temporary directory for one invocation of a **skill-testing tool**, holding every **case** **repeat**'s directory and artifacts until cleanup.
_Avoid_: output directory, results directory

**assertion**:
One named, observable claim in an **output-eval** **case** that must hold for the case to pass.
_Avoid_: requirement, check, criterion

**OpenCode adapter**:
The shared tools package that prepares and runs **role**s, reads the installed OpenCode version, reads **OpenCode transcript**s, writes each role's OpenCode configuration, and composes **permission profile**s for the **skill-testing tool**s.
_Avoid_: OpenCode runner

**OpenCode transcript**:
The JSON event stream OpenCode writes to stdout during a **role run**.

**OpenCode run outcome**:
What the **OpenCode adapter** observed from one captured **role run** and **target skill**: one closed target-call result (error, completed, incomplete, or absent), independent timeout and exit status, other skill calls, run-level errors, malformed input, and final output. It decides neither whether the skill loaded nor whether it triggered.
_Avoid_: run result, transcript verdict

**role**:
The tool-side slot a **skill-testing tool** declares: its working directory, **permission profile**, and agent identity and description. **description-trigger** declares a probe role; **output-eval** declares target, grader, and feedback roles.
_Avoid_: agent, agent configuration

**role run**:
One execution of a **role** with a prompt, model, timeout, and standalone setting, plus its captured streams, exit status, and timeout observation.
_Avoid_: agent run, process run

**permission profile**:
The composed policy for one OpenCode role, owning both its effective access and its OpenCode permission representation.
_Avoid_: permission rules, rule list

**workspace**:
The mutable directory for one **output-eval** **case** **repeat**, holding the case's fixture files and any files the **role** running the **target skill** creates or edits.
_Avoid_: working folder, target folder, sandbox

**original workspace**:
The read-only pre-target fixture state of a **workspace**, kept for the grader and feedback **role**s to compare the produced result against.
_Avoid_: baseline, fixture copy, initial workspace, snapshot
