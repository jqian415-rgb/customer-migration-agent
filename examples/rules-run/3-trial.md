# Trial migration

Rules only: nothing was repaired.

Nothing was sent, and nothing outside this folder was changed.

## Checks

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

## Open items

### type validity

notes: longer than 1000 characters (9)

Impact: 9 values do not fit

Next: Review these items. (Dana Whitfield, needs customer)

- notes: longer than 1000 characters (9)

### value fidelity

country: unknown country (5)

Impact: 5 contacts affected

Next: Review these items. (Dana Whitfield, needs customer)

- country: unknown country (5)

### template tokens

template:T-305 {{lead.csm_name}}: blank for 1200 of 1200 contacts, no default text

Impact: 1 tokens can render blank

Next: Review these items. (Dana Whitfield, needs customer)

- template:T-305 {{lead.csm_name}}: blank for 1200 of 1200 contacts, no default text

### held assets

field:dob; campaign:C-207; campaign:C-208; campaign:C-209; campaign:C-212

Impact: 5 waiting for a person

Next: Review these items. (Dana Whitfield, needs customer)

- field:dob
- campaign:C-207
- campaign:C-208
- campaign:C-209
- campaign:C-212
