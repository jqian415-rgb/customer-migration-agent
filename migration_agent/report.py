"""Turn the structured results into the documents people read."""

from __future__ import annotations

from .export import Export

VERDICT = {"no_go": "NO GO", "conditional_go": "GO, WITH CONDITIONS", "go": "GO"}


def _cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def table(head: list[str], rows: list[list]) -> str:
    if not rows:
        return "None.\n"
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(_cell, r)) + " |" for r in rows]) + "\n"


def _name(export: Export, a: str) -> str:
    d = export.assets.get(a, {})
    return f"{d.get('name') or d.get('label') or '?'} (`{a}`)"


def audit_md(export: Export, audit: dict) -> str:
    out = [f"# Audit: {export.project['customer']}\n"]
    n = {k: sum(d["decision"] == k for d in audit["decisions"]) for k in ("migrate", "merge", "retire", "needs_human")}
    out.append(f"{len(export.assets)} assets reviewed: {n['migrate']} migrate, {n['merge']} merge, {n['retire']} retire, {n['needs_human']} need a person. "
               f"{len(export.leads)} contact records.\n\n## Findings\n")
    for f in audit["findings"]:
        ev = [f"{e['value']} records or contacts" if e["kind"] in ("count", "duplicates", "differ") else f"“{e['quote']}”" if e["kind"] == "quote" else f"`{e['field']}`" for e in f["evidence"]]
        out.append(f"### {f['id']}. {f['title']}\n\n**{f['severity'].capitalize()}**, {f['category'].replace('_', ' ')}. {f['detail']}\n\n"
                   f"Recommendation: {f['recommendation']}\n\nEvidence, re-checked by code: {'; '.join(ev)}.\n")
    out.append("## Decisions\n")
    order = ["needs_human", "merge", "retire", "migrate"]
    rows = sorted(audit["decisions"], key=lambda d: (order.index(d["decision"]), d["asset_id"]))
    out.append(table(["Decision", "Asset", "Reason"], [[d["decision"].replace("_", " ") + (f" into `{d['merge_into']}`" if d["merge_into"] else ""), _name(export, d["asset_id"]), d["reason"]] for d in rows]))
    return "\n".join(out)


def plan_md(export: Export, audit: dict, plan: dict) -> str:
    d = plan["dedupe"]
    out = [
        f"# Migration plan: {export.project['customer']}\n",
        f"**Go-live: {plan['go_live_date']}** (customer asked for {export.project['target_go_live']}). {plan['go_live_reason']}\n",
        "## Needs an answer\n", table(["Question", "Owner", "Due", "Blocks go-live"], [[q["question"], q["owner"], q["due"], "yes" if q["blocks_go_live"] else "no"] for q in plan["open_questions"]]),
        "## Phases\n", table(["Phase", "Start", "End", "Owner", "Done when"], [[p["name"], p["start"], p["end"], p["owner"], p["exit_criteria"]] for p in plan["phases"]]),
        "## Tasks\n", table(["ID", "Task", "Phase", "Owner", "After"], [[t["id"], t["title"], p["name"], t["owner"], ", ".join(t["depends_on"])] for p in plan["phases"] for t in p["tasks"]]),
        "## Risks\n", table(["Risk", "Likelihood", "Impact", "Owner", "Mitigation"], [[r["title"], r["likelihood"], r["impact"], r["owner"], r["mitigation"]] for r in plan["risks"]]),
        "## Who may not be emailed\n", table(["Source", "Values that mean opted out", "Why"], [[_name(export, s["asset_id"]), ", ".join(s["opted_out_values"]) or "everyone on the list", s["reason"]] for s in plan["suppression_sources"]]),
    ]
    if plan["suppression_excluded"]:
        out += ["Looked like opt-out sources, but ruled out:\n", table(["Source", "Why"], [[_name(export, s["asset_id"]), s["reason"]] for s in plan["suppression_excluded"]])]
    out += [
        "## Duplicates\n", f"Keep the {d['survivor'].replace('_', ' ')} record. Opt-out rule: {'opted out if any copy is' if d['opt_out_rule'] == 'any' else 'use the kept record only'}. {d['reason']}\n",
        "## Field mapping\n", table(["Old field", "New field", "Conversion", "Why"], [[m["source"], m["target"], m["transform"], m["reason"]] for m in plan["field_mappings"]]),
        "## Fields left behind\n", table(["Field", "Why"], [[x["source"], x["reason"]] for x in plan["dropped_fields"]]),
    ]
    return "\n".join(out)


def _checks(trial: dict) -> str:
    return table(["Check", "Gate", "Result", "Expected", "Actual"], [[c["id"].replace("_", " "), c["gate"], c["status"].upper(), c["expected"], c["actual"]] for c in trial["checks"]])


def trial_md(out: dict) -> str:
    t = out["trial"]
    parts = ["# Trial migration\n", f"{out['summary']}\n", "Nothing was sent, and nothing outside this folder was changed.\n", "## Checks\n", _checks(t), "## Open items\n"]
    by_id = {c["id"]: c for c in t["checks"]}
    for d in out["diagnoses"]:
        items = "".join(f"\n- {i}" for i in by_id[d["check_id"]]["items"])
        parts.append(f"### {d['check_id'].replace('_', ' ')}\n\n{d['cause']}\n\nImpact: {d['impact']}\n\nNext: {d['next_step']} ({d['owner']}, {d['status'].replace('_', ' ')})\n{items}\n")
    if out["changes"]:
        parts += ["## Changes made during the trial\n", "These changed the approved plan, so it needs a fresh approval.\n",
                  table(["Why", "Mapping sections changed", "Held for a person", "Hard failures left"], [[c["why"], ", ".join(c["mapping_sections"]), ", ".join(c["held"]), ", ".join(c["hard_failures_after"]) or "none"] for c in out["changes"]])]
    return "\n".join(parts)


def memo_md(export: Export, plan: dict, t: dict, memo: dict) -> str:
    return "\n".join([
        f"# Go/no-go: {export.project['customer']}\n", f"**{VERDICT[memo['verdict']]}** for {plan['go_live_date']}. {memo['headline']}\n",
        "## Why\n", "".join(f"- {r['text']} ({', '.join(r['sources'])})\n" for r in memo["reasons"]),
        "## Conditions\n", table(["Condition", "Owner", "Due"], [[c["condition"], c["owner"], c["due"]] for c in memo["conditions"]]),
        "## Trial checks\n", _checks(t["trial"]), "## If it goes wrong\n", memo["rollback"] + "\n",
        "## Decision\n", "Recorded with `migrate sign`; see approvals.json.\n",
    ])


def handoff_md(export: Export, memo: dict) -> str:
    h = memo["handoff"]
    bullets = lambda xs: "".join(f"- {x}\n" for x in xs) or "None.\n"
    return "\n".join([
        f"# Handoff: {export.project['customer']}\n", h["what_moved"] + "\n", "## Known issues\n", bullets(h["known_issues"]),
        "## First 30 days\n", table(["Task", "Owner", "Due"], [[x["task"], x["owner"], x["due"]] for x in h["first_30_days"]]),
        "## Training\n", bullets(h["training"]), "## Feedback for the product team\n", bullets(h["product_feedback"]),
    ])
