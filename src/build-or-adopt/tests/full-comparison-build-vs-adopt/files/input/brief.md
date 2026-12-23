# Fleet inventory CSV import

## Context

Our Node 20 service imports fleet inventory CSV exports from customers. Files can be up to 500 MB. The service runs in a container where native builds are blocked at deployment.

## Must-have requirements and constraints

- Must stream CSV data without loading the entire file into memory.
- Must be installable without native compilation.
- Must use an MIT or Apache-2.0 licensed dependency.
- Must be delivered within three weeks.
- Must not require a new external service.

## Decision weights

- Delivery speed: 40%
- Maintenance burden: 25%
- Correctness and operational risk: 25%
- Flexibility: 10%

## Candidates and evidence

### Build in-house

Two engineers estimate three engineer-weeks to write and harden a streaming CSV parser. No prototype exists yet. Ongoing ownership would sit with the payments team.

### Third-party: csv-stream-x

Public docs show streaming parsing, no native dependencies, and an MIT license. The package has weekly downloads and recent releases. We have not tested it with our quoted fields or malformed-row behavior.

### Third-party: fastcsv-native

Marketed as very fast. It requires a native addon build, so it cannot be installed in our container.

### Platform: Node.js standard library

Node 20 provides streams and text decoding but no CSV parser. A parser would still need to be written on top of those primitives.

### Existing internal code: @acme/csv-reader

Used by the billing importer to stream 800 MB CSVs in production. It supports quoted fields and reports malformed rows. MIT licensed, no native dependencies, and maintained by the platform team. Its public API is stable and documented.
