# API rate limiting

## Context

We must decide whether to build our own rate limiter or adopt an existing library or platform feature for the public API. We have one week before the design review.

## Must-have requirements and constraints

- Enforce per-token limits across three API instances.
- Add no more than 5 ms median latency.
- Must run on our current Redis-backed infrastructure.

## What we know

- The platform load balancer offers no rate-limiting feature.
- Two third-party libraries were suggested: token-bucket-js and sliding-window-redis. We have not reviewed their source, license, maintenance status, or behavior under concurrent traffic.
- We have not measured our peak request patterns or how much latency each option adds.
- An internal team mentions an old limiter in a repository we have not inspected.
