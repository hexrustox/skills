# Code Spec Template

Copy the skeleton, replace every placeholder, and delete the guidance. The frontmatter format is exact: `covers:` is a block list of repo-relative git pathspecs, and `verified:` is written by `scripts/spec_status.py --write`. The fingerprint excludes `docs/specs/` itself.

```markdown
---
covers:
  - <repo-relative pathspec>
  - <repo-relative pathspec>
verified: sha256:pending
---

# <Domain name>

## Purpose

<One paragraph: what this module is for, who calls it, and the boundary it owns. Define a module-local term here at first use.>

## Interface

<The entry points callers use, their inputs and outputs, and the guarantees attached to them. Name symbols in backticks. A short table is fine when there are several entry points.>

| Entry point | Input | Result or effect |
| --- | --- | --- |
| `<symbol>` | <...> | <...> |

## Behavior

<The main flows, numbered or separated by subheading. For each: the trigger, the steps that matter, the state transitions, and the observable result. Cover the paths a reader must know to predict behavior, not every branch.>

## State and invariants

<What persists or is held in memory, how it changes, and what must always be true. Include ordering, transaction boundaries, concurrency, and lifecycle. Say "Stateless" explicitly when there is no state.>

## Failure semantics

<What can fail, how it is detected, what the caller sees, and what is retried, compensated, or left partial. A table works well.>

| Failure | Detection | Caller sees | Recovery |
| --- | --- | --- | --- |
| <...> | <...> | <...> | <...> |

## Boundaries

<What this module deliberately does not do, and which spec, ADR, or external system owns the adjacent concern. Link relative files.>

## Open questions

<Genuine unknowns or contradictions, each with the evidence needed to settle it. Write "None" if there are none. Do not use this as a scratch pad.>

## Sources

<Where a reader should start. File-level paths and symbols, no line numbers.>

- `<path>` — `<symbol>`
- `<test path>` — <what the tests establish>
```

## Section guidance

- **Purpose** — one paragraph, no history. If the module has no coherent purpose, that is a design finding; report it.
- **Interface** — the contract, not a method list. Include error types and side effects that callers depend on.
- **Behavior** — the heart of the translation. Prefer numbered flows and state transitions. Do not narrate syntax.
- **State and invariants** — include the schema or config files that encode state in `covers:` when the prose depends on them.
- **Failure semantics** — retries, timeouts, idempotency, partial failure, and what the caller can do about it.
- **Boundaries** — prevents the spec from becoming the whole system. Link adjacent specs and ADRs.
- **Open questions** — the honesty valve. An unanswered question is better than a confident guess.
- **Sources** — file-level anchors only; line numbers rot. Keep every file named here inside `covers:` so a move or edit invalidates the spec.

## Worked example

The hash below is illustrative; `--write` generates the real one.

```markdown
---
covers:
  - src/checkout/coupons/**
verified: sha256:9f2c1ab7d4e6f8a0b1c3d5e7f9a2b4c6d8e0f1a3b5c7d9e1f3a5b7c9d1e3f5a7
---

# Coupon redemption

## Purpose

Applies a coupon to a cart, records the redemption against the customer, and returns the discounted cart. `CheckoutService` calls it during checkout; it does not calculate tax or choose between competing coupons.

## Interface

`redeemCoupon(cartId, code, customerId)` returns a `Redemption` or throws a `CouponError` with one of `unknown_code`, `not_started`, `expired`, `limit_reached`, `below_minimum`, or `already_redeemed`. The returned `Redemption` carries the discount in minor units and the coupon's `stackable` flag.

| Entry point | Input | Result or effect |
| --- | --- | --- |
| `redeemCoupon` | cart, code, customer | `Redemption`, or `CouponError` |
| `revokeRedemption` | redemption id | marks the redemption revoked; no refund is issued |

## Behavior

1. **Validation.** The code is looked up case-insensitively. An unknown code fails with `unknown_code` before any state is read.
2. **Eligibility.** The coupon must be active, inside its start and end window, and the cart subtotal must meet `minimumSubtotal`. Failure is reported before the discount is calculated.
3. **Limit.** A customer may redeem a coupon once unless the coupon is `repeatable`. The limit is enforced by a unique constraint, not by the pre-check alone; a concurrent duplicate is mapped to `already_redeemed`.
4. **Application.** The discount is the smaller of the percentage of the subtotal and `maxDiscount`, and never exceeds the subtotal. A non-stackable coupon replaces any existing coupon discount; a stackable one adds to it.
5. **Persistence.** The redemption row and the cart's discount are written in one transaction. The `coupon.redeemed` event is emitted only after the transaction commits.

## State and invariants

- A redemption is unique on `(coupon_id, customer_id)` unless `repeatable`.
- The cart discount is never negative and never exceeds the subtotal.
- A revoked redemption stays in the table for audit; it no longer counts toward the limit.
- The event log may lag the transaction; consumers must tolerate at-least-once delivery.

## Failure semantics

| Failure | Detection | Caller sees | Recovery |
| --- | --- | --- | --- |
| Expired coupon | `ends_at` in the past | `expired` | Choose another coupon |
| Duplicate concurrent redemption | unique constraint | `already_redeemed` | Read the existing redemption |
| Event publish fails after commit | publisher error | checkout succeeds; event is retried | Replay from the outbox |

## Boundaries

- Tax and shipping are owned by `docs/specs/pricing.md`.
- Refunds revoke the redemption through `revokeRedemption`; this module does not issue money back.
- Coupon creation and campaign scheduling are outside this module.

## Open questions

- `stackable` coupons can combine with each other, but the glossary says "one coupon per cart." Is stacking intended, or should the second coupon replace the first? The code currently adds them.

## Sources

- `src/checkout/coupons/redeem.ts` — `redeemCoupon`
- `src/checkout/coupons/errors.ts` — `CouponError`
- `src/checkout/coupons/redeem.test.ts` — eligibility, limit, and concurrency contract
```
