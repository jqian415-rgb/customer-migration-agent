# Go/no-go: Larkfield Analytics (fictional)

**NO GO** for 2026-12-08. Do not go live: hard checks failed in the trial.

## Why

- type validity: expected every value fits its target field; got 9 values do not fit. (type_validity)

## Conditions

| Condition | Owner | Due |
|---|---|---|
| Hard check failed: type_validity | Dana Whitfield | 2026-12-08 |

## Trial checks

| Check | Gate | Result | Expected | Actual |
|---|---|---|---|---|
| record parity | hard | PASS | 1200 | 1200 |
| field coverage | hard | PASS | every field mapped, dropped with a reason, or used for opt-outs | 0 fields not covered |
| type validity | hard | FAIL | every value fits its target field | 9 values do not fit |
| suppression sources reviewed | hard | PASS | every field or list that looks like an opt-out source is used or ruled out | 0 not reviewed |
| optout parity | hard | PASS | 168 opted-out contacts stay opted out | 0 would become mailable |
| ruled out optouts | soft | PASS | ruling out an opt-out source makes nobody mailable | 0 contacts become mailable because their source was ruled out |
| no over suppression | hard | PASS | nobody is opted out without a source saying so | 0 contacts opted out without support |
| list membership | hard | PASS | 5 migrated lists keep their members | 0 lists short |
| broken references | hard | PASS | every migrated asset finds what it uses | 0 broken |
| automation loops | hard | PASS | no migrated campaigns trigger each other in a circle | 0 loops |
| value fidelity | soft | WARN | no value is lost or cut in conversion | 5 contacts affected |
| field conflicts | soft | PASS | merged source fields agree | 0 values overridden by a higher-priority field |
| template tokens | soft | WARN | personalised text always has a value or a default | 1 tokens can render blank |
| held assets | soft | WARN | every asset has a decision | 5 waiting for a person |

## If it goes wrong

Keep the old platform running and its campaigns paused, not deleted, until hypercare ends. The implementation lead and the customer sponsor decide together.

## Decision

Recorded with `migrate sign`; see approvals.json.
