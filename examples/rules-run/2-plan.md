# Migration plan: Larkfield Analytics (fictional)

**Go-live: 2026-12-08** (customer asked for 2026-11-25). The requested date, 2026-11-25, falls in a blackout; this is the first safe week after it.

## Needs an answer

| Question | Owner | Due | Blocks go-live |
|---|---|---|---|
| What should happen to field:dob? Sensitive and unused. | Dana Whitfield | 2026-10-19 | no |
| What should happen to campaign:C-207? Part of a loop of campaigns that call each other. | Dana Whitfield | 2026-10-19 | no |
| What should happen to campaign:C-208? Part of a loop of campaigns that call each other. | Dana Whitfield | 2026-10-19 | no |
| What should happen to campaign:C-209? Part of a loop of campaigns that call each other. | Dana Whitfield | 2026-10-19 | no |
| What should happen to campaign:C-212? Uses template:T-399, which does not exist. | Dana Whitfield | 2026-10-19 | no |

## Phases

| Phase | Start | End | Owner | Done when |
|---|---|---|---|---|
| Foundation | 2026-10-05 | 2026-10-12 | Morgan Lee | Set up the account, sending domain and CRM connection: done and checked. |
| Data | 2026-10-12 | 2026-10-23 | Morgan Lee | Import contacts, lists and opt-outs: done and checked. |
| Rebuild | 2026-10-23 | 2026-11-05 | Morgan Lee | Rebuild templates, forms and campaigns: done and checked. |
| Trial | 2026-11-05 | 2026-11-14 | Morgan Lee | Run the trial migration and review the checks: done and checked. |
| Warmup | 2026-11-14 | 2026-12-07 | Morgan Lee | Raise sending volume step by step: done and checked. |
| Cutover | 2026-12-07 | 2026-12-08 | Morgan Lee | Switch forms and campaigns, stop the old platform: done and checked. |
| Hypercare | 2026-12-08 | 2027-01-07 | Morgan Lee | Watch results daily and hand over: done and checked. |

## Tasks

| ID | Task | Phase | Owner | After |
|---|---|---|---|---|
| T1 | Set up the account, sending domain and CRM connection | Foundation | Morgan Lee |  |
| T2 | Import contacts, lists and opt-outs | Data | Morgan Lee | T1 |
| T3 | Rebuild templates, forms and campaigns | Rebuild | Morgan Lee | T2 |
| T4 | Run the trial migration and review the checks | Trial | Morgan Lee | T3 |
| T5 | Raise sending volume step by step | Warmup | Morgan Lee | T4 |
| T6 | Switch forms and campaigns, stop the old platform | Cutover | Morgan Lee | T5 |
| T7 | Watch results daily and hand over | Hypercare | Morgan Lee | T6 |

## Risks

| Risk | Likelihood | Impact | Owner | Mitigation |
|---|---|---|---|---|
| Webinar Reminder uses template:T-399, which does not exist | high | high | Morgan Lee | Repair the reference or retire the asset. |
| Campaigns call each other in a loop: campaign:C-207 -> campaign:C-208 -> campaign:C-209 | high | high | Morgan Lee | Break the loop before rebuilding. |
| Duplicate records disagree on unsubscribe | high | high | Morgan Lee | Treat a person as opted out if any of their records is. |
| EU Email Preference holds opt-outs the unsubscribe flag does not | high | high | Morgan Lee | Use it as an opt-out source. |
| Legal hold - J. Moss holds opt-outs the unsubscribe flag does not | high | high | Morgan Lee | Use it as an opt-out source. |

## Who may not be emailed

| Source | Values that mean opted out | Why |
|---|---|---|
| Unsubscribed (`field:unsubscribed`) | true | Records who may not be emailed. |
| Email Invalid (`field:email_invalid`) | true | Records who may not be emailed. |
| Marketing Suspended (`field:marketing_suspended`) | true | Records who may not be emailed. |
| EU Email Preference (`field:eu_email_pref`) | no | Records who may not be emailed. |
| Legal hold - J. Moss (`list:L-104`) | everyone on the list | Records who may not be emailed. |

## Duplicates

Keep the most recent record. Opt-out rule: opted out if any copy is. Newest details win; an opt-out on any copy counts.

## Field mapping

| Old field | New field | Conversion | Why |
|---|---|---|---|
| email | email | lowercase | Same field in the target. |
| first_name | first_name | copy | Same field in the target. |
| last_name | last_name | copy | Same field in the target. |
| company | company | copy | Same field in the target. |
| job_title | job_title | copy | Same field in the target. |
| country | country | country_iso2 | Same field in the target. |
| industry | industry | copy | Same field in the target. |
| annual_revenue | annual_revenue | parse_money | Same field in the target. |
| lead_score | lead_score | to_integer | Same field in the target. |
| lifecycle_stage | lifecycle_stage | copy | Same field in the target. |
| trial_start | trial_start | date_flexible | Same field in the target. |
| notes | notes | copy | Same field in the target. |
| owner_email | owner_email | copy | Same field in the target. |
| crm_id | crm_id | copy | Same field in the target. |
| created_at | created_at | copy | Same field in the target. |
| updated_at | updated_at | copy | Same field in the target. |
| Industry__c | custom.industry__c | copy | No standard field; keep as custom. |
| csm_name | custom.csm_name | copy | No standard field; keep as custom. |

## Fields left behind

| Field | Why |
|---|---|
| dob | Audit decision: needs_human. |
| utm_source_old | Audit decision: retire. |
