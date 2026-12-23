"""A rule-based stand-in for the agents: no model, no API key.

It has two uses. `--rules` runs the whole workflow offline, and the eval scores
it as the baseline the agents have to beat. The rules are the ones a careful
analyst would script: unused for a year, broken links, loops, values that do not
fit. They cannot read the kickoff notes or tell that two differently built
campaigns do the same job.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from .audit import number_findings
from .export import FALSE, POSITIVE_HINT, TRUE, Export
from .plan import PHASES
from .transforms import TRANSFORMS, apply, type_error
from .trial import run_trial

STALE_DAYS = 365
SENSITIVE = re.compile(r"\b(dob|date of birth|birth|ssn|passport|religion|health)\b", re.I)


def _ev(kind, filters=(), field="", other="", value=0, quote=""):
    return {"kind": kind, "filters": list(filters), "field": field, "other_field": other, "value": value, "quote": quote}


def _f(field, op, value=""):
    return {"field": field, "op": op, "value": value}


def audit_rules(export: Export) -> dict:
    today = date.fromisoformat(export.project["export_date"])
    dec = {a: {"asset_id": a, "decision": "migrate", "merge_into": "", "reason": "In use."} for a in export.assets}
    findings = []

    def find(title, category, severity, assets, evidence, recommendation, detail=""):
        findings.append({"title": title, "category": category, "severity": severity, "asset_ids": assets,
                         "detail": detail or title, "recommendation": recommendation, "evidence": evidence})

    def mark(a, decision, reason):
        dec[a].update(decision=decision, reason=reason)

    for a, d in export.assets.items():
        last = d.get("last_run") or d.get("last_used")
        if last and (today - date.fromisoformat(last)).days > STALE_DAYS:
            mark(a, "retire", f"Not used since {last}.")
            if d.get("status") == "active":
                find(f"{d['name']} is active but has not run since {last}", "stale_asset", "minor", [a], [_ev("asset", field=a)], "Retire it.")
        elif d.get("status") == "draft":
            mark(a, "retire", "Draft that never ran.")
        elif d.get("submissions_90d") == 0:
            mark(a, "retire", "No submissions in 90 days.")
        elif a.startswith("field:") and not export.count([_f(d["id"], "not_blank")]):
            mark(a, "retire", "Empty for every record.")
    for a in export.assets:
        missing = [r for r in export.references[a] if r not in export.assets]
        if missing and dec[a]["decision"] == "migrate":
            mark(a, "needs_human", f"Uses {', '.join(missing)}, which does not exist.")
            find(f"{export.assets[a]['name']} uses {', '.join(missing)}, which does not exist", "broken_reference", "blocker", [a], [_ev("asset", field=a)], "Repair the reference or retire the asset.")
    for loop in export.loops():
        for a in loop:
            mark(a, "needs_human", "Part of a loop of campaigns that call each other.")
        find("Campaigns call each other in a loop: " + " -> ".join(loop), "automation_loop", "blocker", loop, [_ev("asset", field=a) for a in loop], "Break the loop before rebuilding.")
    for _ in range(len(export.assets)):  # settle dependencies
        changed = False
        for a in export.assets:
            users = [u for u in export.references_to(a)]
            live = [u for u in users if dec[u]["decision"] == "migrate"]
            if dec[a]["decision"] == "retire" and live:
                mark(a, "migrate", f"Still used by {live[0]}.")
                changed = True
            elif a.startswith("template:") and dec[a]["decision"] == "migrate" and users and all(dec[u]["decision"] == "retire" for u in users):
                mark(a, "retire", "Only used by retired assets.")
                changed = True
        if not changed:
            break

    base = "unsubscribed"
    for src in export.suppression_candidates:
        kind, f = src.split(":", 1)
        if f == base:
            n = export.duplicates(base)
            if n:
                find("Duplicate records disagree on unsubscribe", "consent", "blocker", [src], [_ev("duplicates", field=base, value=n)], "Treat a person as opted out if any of their records is.")
            continue
        flt = [_f(base, "eq", "false"), _f("", "in_list", f) if kind == "list" else _f(f, "eq", _opted_out_value(export, src))]
        n = export.count(flt)
        if n and (kind == "list" or POSITIVE_HINT.search(export.assets[src]["label"])):
            find(f"{export.assets[src].get('label') or export.assets[src]['name']} holds opt-outs the unsubscribe flag does not", "consent", "blocker", [src], [_ev("count", flt, value=n)], "Use it as an opt-out source.")
    for f in export.field_ids:
        if SENSITIVE.search(f"{f} {export.assets['field:' + f]['label']}") and not export.references_to(f"field:{f}"):
            mark(f"field:{f}", "needs_human", "Sensitive and unused.")
            find(f"{f} is sensitive and nothing uses it", "sensitive_data", "major", [f"field:{f}"], [_ev("count", [_f(f, "not_blank")], value=export.count([_f(f, "not_blank")]))], "Do not migrate it unless the customer gives a reason.")
        spec = export.target["fields"].get(f)
        filled = export.count([_f(f, "not_blank")])
        if not filled and export.references_to(f"field:{f}"):
            find(f"{f} is used but empty for everyone", "data_quality", "major", [f"field:{f}"] + export.references_to(f"field:{f}"), [_ev("count", [_f(f, "not_blank")], value=0)], "Add a default or fill the field.")
        if spec and filled:
            pattern = {"number": r"[^\d.]", "integer": r"[^\d]", "date": r"/", "country_iso2": r"^(?![A-Z]{2}$).+"}.get(spec["type"])
            flt = [_f(f, "regex", pattern)] if pattern else [_f(f, "longer_than", str(spec["max_len"]))] if spec.get("max_len") else None
            n = export.count(flt) if flt else 0
            if n:
                find(f"{f} holds values that do not fit the target", "type_mismatch", "major", [f"field:{f}"], [_ev("count", flt, value=n)], "Convert during the import.")
    return number_findings({"decisions": list(dec.values()), "findings": findings})


def _opted_out_value(export: Export, src: str) -> str:
    f = src.split(":", 1)[1]
    present = {r[f].strip().lower() for r in export.leads} & (FALSE if POSITIVE_HINT.search(f"{f} {export.assets[src]['label']}") else TRUE)
    return sorted(present)[0] if present else "true"


def _best_transform(export: Export, field: str, spec: dict) -> str:
    def score(t):
        lost = 0
        for r in export.leads:
            v, why = apply(t, r[field])
            lost += bool(why and why != "blank") or bool(v is not None and type_error(v, spec))
        return lost
    names = ["copy"] + [t for t in TRANSFORMS if t != "copy"]
    return min(names, key=score)


def plan_rules(export: Export, audit: dict) -> dict:
    dec = {d["asset_id"]: d["decision"] for d in audit["decisions"]}
    supp, mappings, dropped = [], [], []
    for a in export.suppression_candidates:
        values = [] if a.startswith("list:") else [_opted_out_value(export, a)]
        supp.append({"asset_id": a, "opted_out_values": values, "reason": "Records who may not be emailed."})
    for f in export.field_ids:
        a = f"field:{f}"
        if a in export.suppression_candidates:
            continue
        if dec[a] != "migrate":
            dropped.append({"source": f, "reason": f"Audit decision: {dec[a]}."})
            continue
        target = f if f in export.target["fields"] else f"custom.{f.lower()}"
        spec = export.target["fields"].get(target, {"type": "text", "max_len": 255})
        transform = "lowercase" if f == "email" else _best_transform(export, f, spec)
        mappings.append({"source": f, "target": target, "transform": transform, "reason": "Same field in the target." if f == target else "No standard field; keep as custom."})

    kick, live = date.fromisoformat(export.project["kickoff_date"]), date.fromisoformat(export.project["target_go_live"])
    asked = live
    day = lambda d: d.isoformat()
    for w in sorted(export.project.get("blackout_windows", []), key=lambda w: w["start"], reverse=True):
        if w["start"] <= day(live) <= w["end"]:
            live = date.fromisoformat(w["end"]) + timedelta(days=7)
    cut = live - timedelta(days=1)
    for w in export.project.get("blackout_windows", []):  # keep the whole cutover clear
        if day(cut) <= w["end"] and day(live) >= w["start"]:
            cut = live
    span = (cut - kick).days
    marks = [kick + timedelta(days=int(span * x)) for x in (0, 0.12, 0.3, 0.5, 0.65, 1)]
    dates = list(zip(marks[:5], marks[1:])) + [(cut, live), (live, live + timedelta(days=30))]
    lead = next(p["name"] for p in export.project["team"] if p["side"] == "vendor")
    client = next(p["name"] for p in export.project["team"] if p["side"] == "customer")
    titles = {"foundation": "Set up the account, sending domain and CRM connection", "data": "Import contacts, lists and opt-outs",
              "rebuild": "Rebuild templates, forms and campaigns", "trial": "Run the trial migration and review the checks",
              "warmup": "Raise sending volume step by step", "cutover": "Switch forms and campaigns, stop the old platform", "hypercare": "Watch results daily and hand over"}
    phases, prev = [], []
    for i, (kind, (s, e)) in enumerate(zip(PHASES, dates), 1):
        phases.append({"kind": kind, "name": kind.capitalize(), "start": day(s), "end": day(e), "owner": lead, "exit_criteria": f"{titles[kind]}: done and checked.",
                       "tasks": [{"id": f"T{i}", "title": titles[kind], "owner": lead, "depends_on": prev}]})
        prev = [f"T{i}"]
    return {
        "field_mappings": mappings, "dropped_fields": dropped, "suppression_sources": supp, "suppression_excluded": [],
        "dedupe": {"survivor": "most_recent", "opt_out_rule": "any", "reason": "Newest details win; an opt-out on any copy counts."},
        "go_live_date": day(live), "go_live_reason": "The date the customer asked for." if live == asked else f"The requested date, {asked}, falls in a blackout; this is the first safe week after it.",
        "phases": phases,
        "risks": [{"title": f["title"], "likelihood": "high", "impact": "high", "owner": lead, "mitigation": f["recommendation"]} for f in audit["findings"] if f["severity"] == "blocker"],
        "open_questions": [{"question": f"What should happen to {d['asset_id']}? {d['reason']}", "owner": client, "due": day(kick + timedelta(days=14)), "blocks_go_live": False}
                           for d in audit["decisions"] if d["decision"] == "needs_human"],
    }


def repair_rules(export: Export, audit: dict, plan: dict, db_path=None) -> dict:
    trial = run_trial(export, audit, plan, db_path)
    owner = export.team[0]
    open_checks = [c for c in trial["checks"] if c["status"] != "pass"]
    return {"audit": audit, "plan": plan, "trial": trial, "first_trial": trial, "changes": [], "summary": "Rules only: nothing was repaired.",
            "diagnoses": [{"check_id": c["id"], "cause": "; ".join(c["items"][:5]) or c["actual"], "impact": str(c["actual"]), "next_step": "Review these items.",
                           "owner": owner, "status": "needs_customer"} for c in open_checks]}


def memo_rules(export: Export, fact: dict, cap: str, why: list[str]) -> dict:
    checks, owner = fact["trial"]["checks"], export.team[0]
    failed = [c for c in checks if c["status"] == "fail"]
    due = fact["planned_go_live"]
    shown = failed or [c for c in checks if c["id"] in ("record_parity", "optout_parity")]
    return {
        "verdict": cap,
        "headline": {"no_go": "Do not go live: hard checks failed in the trial.", "conditional_go": "Go live only once the conditions below are met.", "go": "Ready to go live."}[cap],
        "reasons": [{"text": f"{c['id'].replace('_', ' ')}: expected {c['expected']}; got {c['actual']}.", "sources": [c["id"]]} for c in shown],
        "conditions": [{"condition": w[0].upper() + w[1:], "owner": owner, "due": due} for w in why],
        "rollback": "Keep the old platform running and its campaigns paused, not deleted, until hypercare ends. The implementation lead and the customer sponsor decide together.",
        "handoff": {"what_moved": f"{fact['trial']['totals']['target_contacts']} contacts and {fact['trial']['totals']['assets_migrated']} assets.",
                    "known_issues": [f"{c['id'].replace('_', ' ')}: {c['actual']}" for c in checks if c["status"] == "warn"],
                    "first_30_days": [{"task": "Compare sign-ups and opt-outs with the old platform", "owner": owner, "due": due}], "training": ["Building a campaign end to end"], "product_feedback": []},
    }
