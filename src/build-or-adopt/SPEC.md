# build-or-adopt

## Trigger

**Fire when:**
- Deciding whether a capability should be implemented in-house or adopted from an existing library, platform feature, or internal implementation.
- Choosing among candidate libraries or packages for a given need.
- Reviewing or challenging an existing build-vs-adopt or library-selection decision.

**Do not fire when:**
- The build/adopt choice is already made and the work is integration, migration, or implementation.
- The task is a dedicated security audit or license review.

## Job

Produce an inline, evidence-backed recommendation comparing in-house implementation, third-party libraries, platform/standard-library features, and existing internal code. Done when must-have requirements and constraints are explicit, candidates are compared against predefined gates and weighted axes, evidence and unknowns are distinguished, and the recommendation names total cost of ownership, exit cost, risks, and conditions that would reverse it. When evidence is insufficient, recommend a bounded spike instead of a confident choice.

## Non-goals

- Integrating, migrating to, implementing, or removing the chosen dependency.
- Legal license adjudication or a full security audit.
- Exhaustively surveying an entire ecosystem.
