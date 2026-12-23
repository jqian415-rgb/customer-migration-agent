# Audit: Larkfield Analytics (fictional)

62 assets reviewed: 48 migrate, 0 merge, 9 retire, 5 need a person. 1226 contact records.

## Findings

### A1. Webinar Reminder uses template:T-399, which does not exist

**Blocker**, broken reference. Webinar Reminder uses template:T-399, which does not exist

Recommendation: Repair the reference or retire the asset.

Evidence, re-checked by code: `campaign:C-212`.

### A2. Campaigns call each other in a loop: campaign:C-207 -> campaign:C-208 -> campaign:C-209

**Blocker**, automation loop. Campaigns call each other in a loop: campaign:C-207 -> campaign:C-208 -> campaign:C-209

Recommendation: Break the loop before rebuilding.

Evidence, re-checked by code: `campaign:C-207`; `campaign:C-208`; `campaign:C-209`.

### A3. Duplicate records disagree on unsubscribe

**Blocker**, consent. Duplicate records disagree on unsubscribe

Recommendation: Treat a person as opted out if any of their records is.

Evidence, re-checked by code: 14 records or contacts.

### A4. EU Email Preference holds opt-outs the unsubscribe flag does not

**Blocker**, consent. EU Email Preference holds opt-outs the unsubscribe flag does not

Recommendation: Use it as an opt-out source.

Evidence, re-checked by code: 31 records or contacts.

### A5. Legal hold - J. Moss holds opt-outs the unsubscribe flag does not

**Blocker**, consent. Legal hold - J. Moss holds opt-outs the unsubscribe flag does not

Recommendation: Use it as an opt-out source.

Evidence, re-checked by code: 23 records or contacts.

### A6. country holds values that do not fit the target

**Major**, type mismatch. country holds values that do not fit the target

Recommendation: Convert during the import.

Evidence, re-checked by code: 402 records or contacts.

### A7. annual_revenue holds values that do not fit the target

**Major**, type mismatch. annual_revenue holds values that do not fit the target

Recommendation: Convert during the import.

Evidence, re-checked by code: 78 records or contacts.

### A8. trial_start holds values that do not fit the target

**Major**, type mismatch. trial_start holds values that do not fit the target

Recommendation: Convert during the import.

Evidence, re-checked by code: 46 records or contacts.

### A9. notes holds values that do not fit the target

**Major**, type mismatch. notes holds values that do not fit the target

Recommendation: Convert during the import.

Evidence, re-checked by code: 9 records or contacts.

### A10. dob is sensitive and nothing uses it

**Major**, sensitive data. dob is sensitive and nothing uses it

Recommendation: Do not migrate it unless the customer gives a reason.

Evidence, re-checked by code: 117 records or contacts.

### A11. csm_name is used but empty for everyone

**Major**, data quality. csm_name is used but empty for everyone

Recommendation: Add a default or fill the field.

Evidence, re-checked by code: 0 records or contacts.

### A12. Annual Benchmark Survey is active but has not run since 2025-08-28

**Minor**, stale asset. Annual Benchmark Survey is active but has not run since 2025-08-28

Recommendation: Retire it.

Evidence, re-checked by code: `campaign:C-206`.

### A13. Trade Show 2022 Follow-up is active but has not run since 2022-11-20

**Minor**, stale asset. Trade Show 2022 Follow-up is active but has not run since 2022-11-20

Recommendation: Retire it.

Evidence, re-checked by code: `campaign:C-213`.

## Decisions

| Decision | Asset | Reason |
|---|---|---|
| needs human | Lead Scoring - Behavior (`campaign:C-207`) | Part of a loop of campaigns that call each other. |
| needs human | Lead Scoring - Lifecycle Sync (`campaign:C-208`) | Part of a loop of campaigns that call each other. |
| needs human | Lead Scoring - Recalc (`campaign:C-209`) | Part of a loop of campaigns that call each other. |
| needs human | Webinar Reminder (`campaign:C-212`) | Uses template:T-399, which does not exist. |
| needs human | Date of Birth (`field:dob`) | Sensitive and unused. |
| retire | Annual Benchmark Survey (`campaign:C-206`) | Not used since 2025-08-28. |
| retire | Trade Show 2022 Follow-up (`campaign:C-213`) | Not used since 2022-11-20. |
| retire | Test campaign copy 3 (`campaign:C-215`) | Draft that never ran. |
| retire | UTM Source (old) (`field:utm_source_old`) | Empty for every record. |
| retire | Trade show 2022 badge form (`form:F-503`) | No submissions in 90 days. |
| retire | Trade Show 2022 Badge Scans (`list:L-105`) | Not used since 2022-11-15. |
| retire | TEST - do not use (`list:L-107`) | Not used since 2023-03-01. |
| retire | Fall benchmark survey (`template:T-307`) | Only used by retired assets. |
| retire | Trade show follow-up 2022 (`template:T-309`) | Only used by retired assets. |
| migrate | Welcome Series (`campaign:C-201`) | In use. |
| migrate | OB - New Signup Hello v2 (Dana) (`campaign:C-202`) | In use. |
| migrate | Trial Nurture (`campaign:C-203`) | In use. |
| migrate | Customer Check-in (`campaign:C-204`) | In use. |
| migrate | Monthly Newsletter (`campaign:C-205`) | In use. |
| migrate | MQL Alert to Sales (`campaign:C-210`) | In use. |
| migrate | Assign Owner (utility) (`campaign:C-211`) | In use. |
| migrate | Data Enrichment (`campaign:C-214`) | In use. |
| migrate | Unsubscribe Handler (`campaign:C-216`) | In use. |
| migrate | Industry (SFDC) (`field:Industry__c`) | In use. |
| migrate | Annual Revenue (`field:annual_revenue`) | In use. |
| migrate | Company Name (`field:company`) | In use. |
| migrate | Country (`field:country`) | In use. |
| migrate | Created At (`field:created_at`) | In use. |
| migrate | SFDC Id (`field:crm_id`) | In use. |
| migrate | CSM Name (`field:csm_name`) | Still used by template:T-305. |
| migrate | Email Address (`field:email`) | In use. |
| migrate | Email Invalid (`field:email_invalid`) | In use. |
| migrate | EU Email Preference (`field:eu_email_pref`) | In use. |
| migrate | First Name (`field:first_name`) | In use. |
| migrate | Industry (`field:industry`) | In use. |
| migrate | Job Title (`field:job_title`) | In use. |
| migrate | Last Name (`field:last_name`) | In use. |
| migrate | Lead Score (`field:lead_score`) | In use. |
| migrate | Lifecycle Stage (`field:lifecycle_stage`) | In use. |
| migrate | Marketing Suspended (`field:marketing_suspended`) | In use. |
| migrate | Notes (`field:notes`) | In use. |
| migrate | Lead Owner Email (`field:owner_email`) | In use. |
| migrate | Trial Start Date (`field:trial_start`) | In use. |
| migrate | Unsubscribed (`field:unsubscribed`) | In use. |
| migrate | Updated At (`field:updated_at`) | In use. |
| migrate | Website sign-up (`form:F-501`) | In use. |
| migrate | Start a trial (`form:F-502`) | In use. |
| migrate | Salesforce sync (`integration:I-601`) | In use. |
| migrate | Enrichment webhook (`integration:I-602`) | In use. |
| migrate | Newsletter Subscribers (`list:L-101`) | In use. |
| migrate | Webinar 2026 Registrants (`list:L-102`) | In use. |
| migrate | Trial Users (`list:L-103`) | In use. |
| migrate | Legal hold - J. Moss (`list:L-104`) | In use. |
| migrate | Customers (`list:L-106`) | In use. |
| migrate | Welcome 1 (`template:T-301`) | In use. |
| migrate | Welcome 2 - Getting started (`template:T-302`) | In use. |
| migrate | Trial day 3 (`template:T-303`) | In use. |
| migrate | Trial ending (`template:T-304`) | In use. |
| migrate | Customer check-in (`template:T-305`) | In use. |
| migrate | Monthly newsletter (`template:T-306`) | In use. |
| migrate | Hello from Larkfield (`template:T-308`) | In use. |
| migrate | MQL handoff alert (`template:T-310`) | In use. |
