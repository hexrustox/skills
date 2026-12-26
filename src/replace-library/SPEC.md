# replace-library

## Trigger

Invoke when the user explicitly asks to find a library to replace an in-house implementation or an existing dependency library.

## Job

Find and recommend a library to replace the current implementation, or recommend keeping it. Reconstruct the current behavior, usage surface, constraints, and reason for replacing from code and tests; compare credible replacement libraries against predefined gates and weighted axes using primary-source evidence; and report an inline recommendation with migration cost, total cost of ownership, exit cost, risks, and conditions that would reverse it. When evidence is insufficient, recommend a bounded spike instead of a confident choice.

Done when:

- the branch and current baseline are explicit, including the behavior or used surface that must survive and the concrete reason to replace it;
- gates and weighted axes are set before candidates are searched, and every candidate has a gate result with evidence or an explicit unknown;
- each surviving candidate is compared with keeping the current option on transition cost, lifespan cost, and rollback or exit risk;
- the inline report names the recommendation, decisive evidence, runner-up, comparison, costs, risks, and revisit conditions.

## Non-goals

- Integrating, migrating to, removing, or implementing the chosen replacement.
- Designing, commissioning, or comparing a new in-house implementation.
- Legal license adjudication or a full security audit.
- Exhaustively surveying an entire ecosystem.
