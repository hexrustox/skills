# Description-trigger probes use synthetic competitors

Description-trigger probes that advertise competition need alternatives beside the target skill, but the alternatives must stay part of the authored case contract and must not change the previous target-only results yet. Each case file therefore declares a shared catalogue of synthetic competitors — names and descriptions only — and selects at least one competitor for every case; the target is advertised implicitly and is never listed as a competitor. Validation rejects incoherent catalogues and selections before any probe runs.

## Considered Options

- **Synthetic competitors declared in the case file.** Chosen. Names and descriptions can model a non-owning alternative for positives, a plausible owner for adjacent or out-of-scope negatives, and any non-owning alternative for too-vague negatives. They are self-contained, deterministic, model-free to validate, and can be staged as advertised descriptions without exposing or depending on another skill's instructions.
- **Real repository skills.** Rejected because their names and descriptions change with unrelated work, coupling one skill's trigger cases to other skills' current text and runtime resources. A probe would also measure competition against real implementations rather than the authored boundary, and suites outside this repository would lose their competitors.
- **A built-in fallback competitor.** Rejected because one fixed alternative cannot plausibly own every adjacent task or represent a non-owning alternative for every target. It would impose default competition on cases where none was authored, hiding single-skill fallback as a baseline and preventing authors from choosing the competitor that makes a case diagnostic.
