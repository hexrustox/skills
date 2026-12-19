# Skills Library

Skills authored in this repository and the workflows that test them.

## Language

**description-trigger**:
The run of the `description-trigger` command.
_Avoid_: description evaluation, description testing

**output-eval**:
The run of the `output-eval` command.
_Avoid_: output evaluation, output eval, skill output evaluation

**OpenCode adapter**:
The shared workspace module that prepares and runs **role**s, probes its installed version, reads **OpenCode transcript**s, writes run-directory role configuration, and composes **permission profile**s for the skill-testing tools.
_Avoid_: OpenCode runner

**OpenCode transcript**:
The JSON event stream OpenCode writes to stdout during a run.

**role**:
The tool-side slot a skill-testing tool declares: its working directory, **permission profile**, and agent identity and description.
_Avoid_: agent, agent configuration

**role run**:
One execution of a **role** with a prompt, model, timeout, and standalone setting, plus its captured outcome.
_Avoid_: agent run, process run

**permission profile**:
The composed policy for one OpenCode role, owning both its effective access and its OpenCode permission representation.
_Avoid_: permission rules, rule list
