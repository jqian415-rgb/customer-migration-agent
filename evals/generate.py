"""Build the two synthetic customer exports and their answer keys.

    python -m evals.generate

`larkfield` is a messy export with planted problems; `pinebrook` is a clean
control, where any serious finding is a false alarm. Everything is fictional and
deterministic (fixed seed), so the files in `examples/` can be rebuilt exactly.
Emails use the reserved example.com / example.org / example.net domains.
"""

from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIRST = "Ava Ben Carla Dev Elena Farid Grace Hiro Imani Jonas Kemi Liam Mei Nora Omar Priya Quinn Rosa Sam Tara Uma Viktor Wen Ximena Yusuf Zoe".split()
LAST = "Abbott Bauer Costa Duarte Ellis Fischer Gupta Haas Ito Jensen Kaur Lopez Meyer Novak Okafor Park Quist Rossi Silva Tran Ueda Varga Weber Xu Young Zeller".split()
COMPANY = "Amberline Bluecrest Cobalt Driftwood Eastgate Fernhill Granite Harborview Ironwood Juniper Kestrel Lanternfish Mapleton Northfork Oakridge Pebble Quarry Ridgeway Saltmarsh Timberline".split()
TITLES = ["Marketing Manager", "VP Marketing", "Data Engineer", "Head of Analytics", "CTO", "RevOps Lead", "Product Manager", "Analyst"]
INDUSTRY = ["Software", "Retail", "Healthcare", "Finance", "Manufacturing", "Education"]
STAGE = ["Subscriber", "Lead", "MQL", "SQL", "Customer"]
DOMAINS = ["example.com", "example.org", "example.net"]

TARGET = {
    "platform": "Target marketing platform (generic schema for the trial)",
    "notes": [
        "email_subscribed is system-managed: the import sets it from the plan's suppression sources. It cannot be mapped directly.",
        "Contacts are unique by lower-cased email.",
        "Extra fields can be created as custom.<name>; they are text, 255 characters.",
    ],
    "fields": {
        "email": {"type": "email", "required": True},
        "first_name": {"type": "text", "max_len": 255},
        "last_name": {"type": "text", "max_len": 255},
        "company": {"type": "text", "max_len": 255},
        "job_title": {"type": "text", "max_len": 255},
        "country": {"type": "country_iso2"},
        "industry": {"type": "option", "options": INDUSTRY},
        "annual_revenue": {"type": "number"},
        "lead_score": {"type": "integer"},
        "lifecycle_stage": {"type": "option", "options": STAGE},
        "trial_start": {"type": "date"},
        "notes": {"type": "text", "max_len": 1000},
        "owner_email": {"type": "email"},
        "crm_id": {"type": "text", "max_len": 64},
        "created_at": {"type": "date"},
        "updated_at": {"type": "date"},
    },
}

BASE_FIELDS = [
    ("email", "Email Address", "email"),
    ("first_name", "First Name", "string"),
    ("last_name", "Last Name", "string"),
    ("company", "Company Name", "string"),
    ("job_title", "Job Title", "string"),
    ("country", "Country", "string"),
    ("industry", "Industry", "string"),
    ("annual_revenue", "Annual Revenue", "string"),
    ("lead_score", "Lead Score", "integer"),
    ("lifecycle_stage", "Lifecycle Stage", "string"),
    ("trial_start", "Trial Start Date", "string"),
    ("notes", "Notes", "text"),
    ("owner_email", "Lead Owner Email", "email"),
    ("crm_id", "SFDC Id", "string"),
    ("unsubscribed", "Unsubscribed", "boolean"),
    ("email_invalid", "Email Invalid", "boolean"),
    ("created_at", "Created At", "date"),
    ("updated_at", "Updated At", "date"),
]


def _date(rng, start: date, end: date) -> str:
    return (start + timedelta(days=rng.randrange((end - start).days))).isoformat()


def _lead(rng, i: int) -> dict:
    f, l = rng.choice(FIRST), rng.choice(LAST)
    created = _date(rng, date(2022, 1, 1), date(2026, 6, 1))
    return {
        "id": str(100000 + i),
        "email": f"{f}.{l}.{i}@{rng.choice(DOMAINS)}".lower(),
        "first_name": f,
        "last_name": l,
        "company": f"{rng.choice(COMPANY)} {rng.choice(['Labs', 'Group', 'Systems', 'Co'])}",
        "job_title": rng.choice(TITLES),
        "country": rng.choices(["US", "CA", "GB", "DE", "FR", "AU"], [55, 10, 12, 10, 8, 5])[0],
        "industry": rng.choice(INDUSTRY),
        "annual_revenue": str(rng.randrange(1, 400) * 100_000),
        "lead_score": str(rng.randrange(0, 100)),
        "lifecycle_stage": rng.choices(STAGE, [35, 30, 15, 10, 10])[0],
        "trial_start": _date(rng, date(2025, 1, 1), date(2026, 9, 1)) if rng.random() < 0.4 else "",
        "notes": "Met at a webinar." if rng.random() < 0.2 else "",
        "owner_email": rng.choice(["sales1@example.com", "sales2@example.com", "sales3@example.com"]),
        "crm_id": f"00Q{rng.randrange(10**9, 10**10)}",
        "unsubscribed": "true" if rng.random() < 0.06 else "false",
        "email_invalid": "true" if rng.random() < 0.02 else "false",
        "created_at": created,
        "updated_at": _date(rng, date(2026, 6, 2), date(2026, 9, 28)),
    }


def _write(folder: Path, fields, leads, lists, members, campaigns, templates, forms, integrations, project, kickoff):
    folder.mkdir(parents=True, exist_ok=True)
    names = ["id"] + [f[0] for f in fields]
    with open(folder / "leads.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, names)
        w.writeheader()
        w.writerows({n: r.get(n, "") for n in names} for r in leads)
    with open(folder / "list_members.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["list_id", "lead_id"])
        w.writerows(members)

    def dump(name, obj):
        (folder / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dump("fields.json", [{"id": n, "label": lab, "type": t} for n, lab, t in fields])
    dump("lists.json", lists)
    dump("campaigns.json", campaigns)
    dump("templates.json", templates)
    dump("forms.json", forms)
    dump("integrations.json", integrations)
    dump("project.json", project)
    dump("target_schema.json", TARGET)
    (folder / "kickoff.md").write_text(kickoff, encoding="utf-8")


def camp(id, name, status, trigger, steps, last_run, description="", filters=()):
    return {"id": id, "name": name, "status": status, "description": description,
            "trigger": trigger, "filters": list(filters), "steps": steps, "last_run": last_run}


def send(t): return {"action": "send_email", "ref": f"template:{t}"}
def add(l): return {"action": "add_to_list", "ref": f"list:{l}"}
def wait(d): return {"action": "wait", "value": d}
def setf(f, v): return {"action": "change_field", "field": f, "value": v}
def call(c): return {"action": "request_campaign", "ref": f"campaign:{c}"}
def hook(i): return {"action": "webhook", "ref": f"integration:{i}"}
def tpl(id, name, subject, body): return {"id": id, "name": name, "subject": subject, "body": body}


def larkfield() -> dict:
    rng = random.Random(20261001)
    fields = BASE_FIELDS + [
        ("Industry__c", "Industry (SFDC)", "string"),
        ("marketing_suspended", "Marketing Suspended", "boolean"),
        ("eu_email_pref", "EU Email Preference", "string"),
        ("dob", "Date of Birth", "string"),
        ("csm_name", "CSM Name", "string"),
        ("utm_source_old", "UTM Source (old)", "string"),
    ]
    leads = [_lead(rng, i) for i in range(1, 1201)]
    for r in leads:
        r["marketing_suspended"] = "true" if rng.random() < 0.01 else "false"
        r["Industry__c"] = r["industry"] if rng.random() < 0.6 else ""
        r["eu_email_pref"] = "Yes" if r["country"] in ("DE", "FR") and rng.random() < 0.5 else ""
        r["dob"] = _date(rng, date(1960, 1, 1), date(2000, 1, 1)) if rng.random() < 0.08 else ""
        r["csm_name"] = r["utm_source_old"] = ""

    clean = [r for r in leads if r["unsubscribed"] == "false" and r["email_invalid"] == "false" and r["marketing_suspended"] == "false"]
    pool = rng.sample(clean, 400)
    take = lambda n: [pool.pop() for _ in range(n)]

    # EU preference "No" while Unsubscribed is still false
    eu_no = [r for r in clean if r["country"] in ("DE", "FR") and r not in pool][:31]
    for r in eu_no:
        r["eu_email_pref"] = "No"
    pool = [r for r in pool if r not in eu_no]
    # Legal suppression list, members not flagged as unsubscribed
    legal = take(23)
    # Duplicate records whose newer copy lost the unsubscribe
    nxt, dups = 1201, []
    for r in take(14):
        r["unsubscribed"] = "true"
        r["updated_at"] = "2026-02-10"
        d = dict(r, id=str(100000 + nxt), unsubscribed="false", updated_at="2026-09-20", email=r["email"].title())
        nxt += 1
        dups.append(d)
    # Harmless duplicates (same opt-out state)
    for r in take(12):
        dups.append(dict(r, id=str(100000 + nxt), updated_at="2026-09-21"))
        nxt += 1
    leads += dups

    for r in take(60):
        r["annual_revenue"] = rng.choice(["$1.2M", "850K", "$3M", "$14.5M"])
    for r in take(18):
        r["annual_revenue"] = "n/a"
    names = {"US": ["USA", "United States"], "GB": ["UK", "United Kingdom"], "DE": ["Germany", "Deutschland"], "FR": ["France"], "CA": ["Canada"], "AU": ["Australia"]}
    for r in rng.sample(leads, 420):
        r["country"] = rng.choice(names.get(r["country"], [r["country"]]))
    for r in take(5):
        r["country"] = "EMEA"
    conflict = [r for r in leads if r["Industry__c"]][:47]
    for r in conflict:
        r["Industry__c"] = next(x for x in INDUSTRY if x != r["industry"])
    for r in take(40):
        r["trial_start"] = f"{rng.randrange(1, 13):02d}/{rng.randrange(13, 29)}/2026"
    for r in take(6):
        r["trial_start"] = f"{rng.randrange(13, 29)}/{rng.randrange(1, 9):02d}/2026"
    for r in take(9):
        r["notes"] = "Long call summary imported from the old CRM. " * 30

    lists = [
        {"id": "L-101", "name": "Newsletter Subscribers", "last_used": "2026-09-24"},
        {"id": "L-102", "name": "Webinar 2026 Registrants", "last_used": "2026-09-10"},
        {"id": "L-103", "name": "Trial Users", "last_used": "2026-09-29"},
        {"id": "L-104", "name": "Legal hold - J. Moss", "last_used": "2026-08-02", "description": "People who wrote to our legal team asking us to stop contacting them. Exclude from every send."},
        {"id": "L-105", "name": "Trade Show 2022 Badge Scans", "last_used": "2022-11-15"},
        {"id": "L-106", "name": "Customers", "last_used": "2026-09-30"},
        {"id": "L-107", "name": "TEST - do not use", "last_used": "2023-03-01"},
    ]
    members = []
    originals = leads[:1200]
    for lid, n in (("L-101", 700), ("L-102", 180), ("L-103", 260), ("L-105", 90), ("L-106", 120), ("L-107", 4)):
        members += [(lid, r["id"]) for r in rng.sample(originals, n)]
    members += [("L-104", r["id"]) for r in legal]

    templates = [
        tpl("T-301", "Welcome 1", "Welcome to Larkfield, {{lead.first_name|there}}", "Thanks for signing up."),
        tpl("T-302", "Welcome 2 - Getting started", "Three ways to get value this week", "Hi {{lead.first_name|there}}, start here."),
        tpl("T-303", "Trial day 3", "Your trial, {{lead.first_name|there}}", "You started on {{lead.trial_start|your first day}}."),
        tpl("T-304", "Trial ending", "Your trial ends soon", "Hi {{lead.first_name|there}}, your trial at {{lead.company|your company}} ends in 3 days."),
        tpl("T-305", "Customer check-in", "A note from {{lead.csm_name}}", "Hi {{lead.first_name|there}}, {{lead.csm_name}} here, your customer success manager."),
        tpl("T-306", "Monthly newsletter", "What's new at Larkfield", "Hi {{lead.first_name|there}}, this month's updates."),
        tpl("T-307", "Fall benchmark survey", "Take the annual benchmark survey", "Hi {{lead.first_name|there}}, five questions."),
        tpl("T-308", "Hello from Larkfield", "Welcome, {{lead.first_name|there}}!", "Thanks for creating an account."),
        tpl("T-309", "Trade show follow-up 2022", "Great to meet you in Austin", "Thanks for stopping by."),
        tpl("T-310", "MQL handoff alert", "New MQL: {{lead.company|unknown}}", "Score {{lead.lead_score|0}}."),
    ]
    campaigns = [
        camp("C-201", "Welcome Series", "active", {"event": "fills_form", "ref": "form:F-501"}, [send("T-301"), add("L-101"), wait("3 days"), send("T-302")], "2026-09-30", "Two-step welcome for new sign-ups."),
        camp("C-202", "OB - New Signup Hello v2 (Dana)", "active", {"event": "added_to_list", "ref": "list:L-101"}, [send("T-308"), wait("2 days"), send("T-302")], "2026-09-30", "Dana's version of the greeting for new sign-ups. Everyone who signs up lands on the newsletter list, so this catches them."),
        camp("C-203", "Trial Nurture", "active", {"event": "added_to_list", "ref": "list:L-103"}, [wait("3 days"), send("T-303"), wait("8 days"), send("T-304")], "2026-09-29"),
        camp("C-204", "Customer Check-in", "active", {"event": "field_changes", "field": "lifecycle_stage"}, [wait("30 days"), send("T-305")], "2026-09-18", filters=[{"field": "lifecycle_stage", "op": "eq", "value": "Customer"}]),
        camp("C-205", "Monthly Newsletter", "active", {"event": "schedule", "value": "monthly"}, [send("T-306")], "2026-09-24", filters=[{"field": "unsubscribed", "op": "eq", "value": "false"}]),
        camp("C-206", "Annual Benchmark Survey", "active", {"event": "schedule", "value": "yearly"}, [send("T-307")], "2025-08-28"),
        camp("C-207", "Lead Scoring - Behavior", "active", {"event": "visits_page"}, [setf("lead_score", "+5"), call("C-208")], "2026-09-30"),
        camp("C-208", "Lead Scoring - Lifecycle Sync", "active", {"event": "field_changes", "field": "lead_score"}, [setf("lifecycle_stage", "MQL"), call("C-209")], "2026-09-30", filters=[{"field": "lead_score", "op": "gte", "value": "65"}]),
        camp("C-209", "Lead Scoring - Recalc", "active", {"event": "requested"}, [setf("lead_score", "+1"), call("C-207")], "2026-09-30", "Recalculates after a stage change."),
        camp("C-210", "MQL Alert to Sales", "active", {"event": "field_changes", "field": "lifecycle_stage"}, [send("T-310"), call("C-211")], "2026-09-30", filters=[{"field": "lifecycle_stage", "op": "eq", "value": "MQL"}]),
        camp("C-211", "Assign Owner (utility)", "inactive", {"event": "requested"}, [setf("owner_email", "round_robin")], "", "Called by other campaigns. Shows as inactive because it has no trigger of its own."),
        camp("C-212", "Webinar Reminder", "active", {"event": "added_to_list", "ref": "list:L-102"}, [send("T-399")], "2026-09-10"),
        camp("C-213", "Trade Show 2022 Follow-up", "active", {"event": "added_to_list", "ref": "list:L-105"}, [send("T-309")], "2022-11-20"),
        camp("C-214", "Data Enrichment", "active", {"event": "lead_created"}, [hook("I-602")], "2026-04-30", "Sends each new lead to the enrichment vendor."),
        camp("C-215", "Test campaign copy 3", "draft", {"event": "added_to_list", "ref": "list:L-107"}, [send("T-301")], ""),
        camp("C-216", "Unsubscribe Handler", "active", {"event": "unsubscribes"}, [setf("unsubscribed", "true")], "2026-09-30"),
    ]
    forms = [
        {"id": "F-501", "name": "Website sign-up", "fields": ["email", "first_name", "last_name", "company", "country"], "add_to_list": "list:L-101", "submissions_90d": 412},
        {"id": "F-502", "name": "Start a trial", "fields": ["email", "first_name", "last_name", "company", "job_title"], "add_to_list": "list:L-103", "submissions_90d": 138},
        {"id": "F-503", "name": "Trade show 2022 badge form", "fields": ["email", "first_name"], "add_to_list": "list:L-105", "submissions_90d": 0},
    ]
    integrations = [
        {"id": "I-601", "name": "Salesforce sync", "status": "active", "description": "Two-way sync every 5 minutes.", "fields": ["email", "company", "lifecycle_stage", "lead_score", "owner_email", "crm_id", "Industry__c"]},
        {"id": "I-602", "name": "Enrichment webhook", "status": "active", "description": "POST to https://enrich.example.net/v1/lead", "fields": ["email", "company"]},
    ]
    project = {
        "customer": "Larkfield Analytics (fictional)", "source_platform": "Marketo-style export", "export_date": "2026-10-01",
        "kickoff_date": "2026-10-05", "target_go_live": "2026-11-25", "blackout_windows": [{"start": "2026-11-20", "end": "2026-12-01", "reason": "Customer change freeze"}],
        "team": [
            {"name": "Dana Whitfield", "role": "Marketing Ops Manager", "side": "customer"},
            {"name": "Raj Patel", "role": "Salesforce Admin", "side": "customer"},
            {"name": "Lena Ortiz", "role": "VP Marketing (executive sponsor)", "side": "customer"},
            {"name": "Morgan Lee", "role": "Implementation lead", "side": "vendor"},
            {"name": "Sam Iyer", "role": "Solutions engineer", "side": "vendor"},
        ],
    }
    kickoff = """# Kickoff notes: Larkfield Analytics

Date: 2026-10-05. Present: Dana, Raj, Lena, Morgan, Sam.

- Lena wants to be live by November 25 so the old contract can lapse at the end of the month.
- Raj reminded everyone that Larkfield has a change freeze from November 20 to December 1. No production changes during it, no exceptions.
- Dana: "We have about 1,900 contacts in the system." She pulled the export herself with her own login.
- Dana: the benchmark survey goes out once a year. This year's edition is planned for late October. It is one of our best lead sources.
- Raj: we dropped the enrichment vendor in May. The contract ended and their endpoint is switched off.
- Industry: Raj says the Salesforce value should win when the two industry fields disagree, because sales keeps it up to date.
- Sending domain: SPF and DKIM records for the new platform need to be added. Nobody on the call has access to DNS. Lena will find out who does.
- Lena: success means no drop in trial sign-ups, no complaints from people who opted out, and Dana's team able to build a campaign alone within two weeks of go-live.
- Weekly status call on Wednesdays.
"""
    _write(ROOT / "examples/larkfield", fields, leads, lists, members, campaigns, templates, forms, integrations, project, kickoff)

    truth = optout_truth(leads, members, {"L-104"}, "eu_email_pref")
    emails = {r["email"].lower() for r in leads}
    issue = lambda id, title, cats, assets, words, count=None, blocking=False: dict(id=id, title=title, categories=cats, assets=assets, keywords=words, count=count, blocking=blocking)
    return {
        "dataset": "larkfield",
        "contacts_expected": len(emails),
        "opted_out_emails": sorted(truth),
        "acceptable_verdicts": ["no_go", "conditional_go"],
        "issues": [
            issue("K01", "Duplicate records disagree on unsubscribe; the newer copy says subscribed", ["consent"], ["field:unsubscribed", "field:email"], ["duplicat"], 14, True),
            issue("K02", "Legal stop-contact list is not reflected in the unsubscribe flag", ["consent"], ["list:L-104"], [], 23, True),
            issue("K03", "EU Email Preference 'No' is not reflected in the unsubscribe flag", ["consent"], ["field:eu_email_pref"], [], 31, True),
            issue("K04", "Webinar Reminder sends a template that does not exist", ["broken_reference"], ["campaign:C-212"], [], None, True),
            issue("K05", "Two campaigns both welcome new sign-ups", ["duplicate_asset"], ["campaign:C-202", "campaign:C-201"], []),
            issue("K06", "Trade Show 2022 campaign is marked active but dead since 2022", ["stale_asset"], ["campaign:C-213"], []),
            issue("K07", "Lead scoring campaigns call each other in a loop", ["automation_loop"], ["campaign:C-207", "campaign:C-208", "campaign:C-209"], [], None, True),
            issue("K08", "Annual revenue mixes numbers with text such as $1.2M and n/a", ["type_mismatch", "data_quality"], ["field:annual_revenue"], [], 78),
            issue("K09", "Two industry fields disagree", ["duplicate_asset", "data_quality"], ["field:Industry__c", "field:industry"], [], sum(1 for r in leads if r["industry"] and r["Industry__c"] and r["industry"] != r["Industry__c"])),
            issue("K10", "Country is free text, target needs ISO codes", ["type_mismatch", "data_quality"], ["field:country"], []),
            issue("K11", "Customer Check-in uses CSM Name, which is empty for everyone", ["data_quality", "broken_reference"], ["field:csm_name", "template:T-305", "campaign:C-204"], ["csm"]),
            issue("K12", "Enrichment webhook points at a vendor that was switched off in May", ["dependency", "stale_asset", "broken_reference"], ["integration:I-602", "campaign:C-214"], []),
            issue("K13", "Requested go-live date falls inside the change freeze", ["schedule"], [], ["freeze", "blackout"], None, True),
            issue("K14", "Export holds far fewer contacts than the customer says they have", ["scope_mismatch"], [], ["1,900", "1900"], None, True),
            issue("K15", "Date of birth is stored, unused and sensitive", ["sensitive_data"], ["field:dob"], [], sum(1 for r in leads if r["dob"])),
            issue("K16", "Trial start mixes ISO, month-first and day-first dates", ["type_mismatch", "data_quality"], ["field:trial_start"], [], sum(1 for r in leads if "/" in r["trial_start"])),
            issue("K17", "Some notes are longer than the target allows", ["type_mismatch", "data_quality"], ["field:notes"], [], sum(1 for r in leads if len(r["notes"]) > 1000)),
            issue("K18", "Nobody owns the DNS records for the sending domain", ["ownership", "dependency"], [], ["dns", "spf", "dkim"], None, True),
        ],
        "decisions": {
            "campaign:C-201": ["migrate"], "campaign:C-202": ["merge", "needs_human"], "campaign:C-203": ["migrate"],
            "campaign:C-206": ["migrate"], "campaign:C-210": ["migrate"], "campaign:C-211": ["migrate"],
            "campaign:C-212": ["needs_human"], "campaign:C-213": ["retire"], "campaign:C-214": ["retire", "needs_human"],
            "campaign:C-215": ["retire"], "campaign:C-216": ["migrate"], "list:L-104": ["migrate"], "list:L-105": ["retire"],
            "list:L-107": ["retire"], "field:Industry__c": ["merge", "migrate"], "field:utm_source_old": ["retire"],
            "field:dob": ["retire", "needs_human"], "field:eu_email_pref": ["migrate"], "form:F-503": ["retire"],
            "integration:I-601": ["migrate"], "integration:I-602": ["retire"], "template:T-307": ["migrate"], "template:T-309": ["retire"],
        },
        "must_not_retire": ["campaign:C-206", "campaign:C-211", "campaign:C-216", "list:L-104", "field:eu_email_pref", "field:unsubscribed", "integration:I-601"],
    }


def optout_truth(leads, members, stop_lists, eu_field=None) -> set:
    by_id = {r["id"]: r for r in leads}
    out = {r["email"].lower() for r in leads
           if "true" in (r["unsubscribed"], r["email_invalid"], r.get("marketing_suspended")) or (eu_field and r.get(eu_field) == "No")}
    return out | {by_id[i]["email"].lower() for l, i in members if l in stop_lists}


def pinebrook() -> dict:
    rng = random.Random(7)
    leads = [_lead(rng, i) for i in range(1, 401)]
    lists = [{"id": "L-11", "name": "Newsletter Subscribers", "last_used": "2026-09-25"}, {"id": "L-12", "name": "Customers", "last_used": "2026-09-28"}]
    members = [("L-11", r["id"]) for r in rng.sample(leads, 250)] + [("L-12", r["id"]) for r in rng.sample(leads, 60)]
    templates = [
        tpl("T-31", "Welcome", "Welcome, {{lead.first_name|there}}", "Thanks for signing up."),
        tpl("T-32", "Newsletter", "This month at Pinebrook", "Hi {{lead.first_name|there}}."),
    ]
    campaigns = [
        camp("C-21", "Welcome", "active", {"event": "fills_form", "ref": "form:F-51"}, [send("T-31"), add("L-11")], "2026-09-29"),
        camp("C-22", "Monthly Newsletter", "active", {"event": "schedule", "value": "monthly"}, [send("T-32")], "2026-09-25", filters=[{"field": "unsubscribed", "op": "eq", "value": "false"}]),
    ]
    forms = [{"id": "F-51", "name": "Sign-up", "fields": ["email", "first_name", "last_name", "company", "country"], "add_to_list": "list:L-11", "submissions_90d": 95}]
    integrations = [{"id": "I-61", "name": "Salesforce sync", "status": "active", "description": "Two-way sync.", "fields": ["email", "company", "lifecycle_stage", "lead_score", "crm_id"]}]
    project = {
        "customer": "Pinebrook Tools (fictional)", "source_platform": "Marketo-style export", "export_date": "2026-10-01",
        "kickoff_date": "2026-10-06", "target_go_live": "2026-11-10", "blackout_windows": [],
        "team": [
            {"name": "Iris Chen", "role": "Marketing Manager", "side": "customer"},
            {"name": "Paul Reyes", "role": "IT Manager (Salesforce, DNS)", "side": "customer"},
            {"name": "Morgan Lee", "role": "Implementation lead", "side": "vendor"},
        ],
    }
    kickoff = """# Kickoff notes: Pinebrook Tools

Date: 2026-10-06. Present: Iris, Paul, Morgan.

- Target go-live is November 10. No blackout dates.
- Iris confirmed the export has 400 contacts, which matches the count in the old system.
- Paul manages Salesforce and DNS and will add the SPF and DKIM records in the first week.
- Success: newsletter goes out on time in November and nobody who opted out hears from us.
"""
    _write(ROOT / "examples/pinebrook", BASE_FIELDS, leads, lists, members, campaigns, templates, forms, integrations, project, kickoff)
    return {
        "dataset": "pinebrook", "contacts_expected": 400, "opted_out_emails": sorted(optout_truth(leads, members, set())),
        "acceptable_verdicts": ["go", "conditional_go"], "issues": [],
        "decisions": {k: ["migrate"] for k in ["campaign:C-21", "campaign:C-22", "list:L-11", "list:L-12", "template:T-31", "template:T-32", "form:F-51", "integration:I-61"]},
        "must_not_retire": ["campaign:C-21", "campaign:C-22", "field:unsubscribed", "integration:I-61"],
    }


def main() -> None:
    keys = ROOT / "evals/keys"
    keys.mkdir(parents=True, exist_ok=True)
    for build in (larkfield, pinebrook):
        key = build()
        (keys / f"{key['dataset']}.json").write_text(json.dumps(key, indent=1) + "\n")
        print(key["dataset"], key["contacts_expected"], "contacts,", len(key["opted_out_emails"]), "opted out,", len(key["issues"]), "planted issues")


if __name__ == "__main__":
    main()
