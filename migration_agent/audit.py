"""Stage 1: decide what happens to every asset, and list the problems found."""

from __future__ import annotations

import json

from .export import EMAIL, OPS, Export
from .loop import DATA_RULE, INT, STR, Trace, arr, enum, obj, run_agent, tool

CATEGORIES = ["consent", "broken_reference", "duplicate_asset", "stale_asset", "automation_loop", "data_quality", "type_mismatch",
              "sensitive_data", "dependency", "scope_mismatch", "schedule", "ownership", "other"]
FILTERS = arr(obj({"field": {**STR, "description": "Field id without prefix. Empty for in_list / not_in_list."},
                   "op": enum(*OPS), "value": {**STR, "description": "Empty for blank / not_blank. List id for in_list."}}))
EVIDENCE = arr(obj({
    "kind": enum("count", "duplicates", "differ", "asset", "quote"),
    "filters": {**FILTERS, "description": "For count: all must match."},
    "field": {**STR, "description": "duplicates: field whose values conflict (or empty). differ: first field. asset: asset id."},
    "other_field": {**STR, "description": "differ: second field."},
    "value": {**INT, "description": "count / duplicates / differ: the number. Otherwise 0."},
    "quote": {**STR, "description": "quote: exact words from the kickoff notes."},
}))
SUBMIT = tool("submit_audit", "Deliver the finished audit.", {
    "decisions": arr(obj({
        "asset_id": STR, "decision": enum("migrate", "merge", "retire", "needs_human"),
        "merge_into": {**STR, "description": "Asset id, only for merge. Otherwise empty."}, "reason": STR,
    })),
    "findings": arr(obj({
        "title": STR, "category": enum(*CATEGORIES), "severity": enum("blocker", "major", "minor"),
        "asset_ids": arr(STR), "detail": STR, "recommendation": STR, "evidence": EVIDENCE,
    })),
})
READ_TOOLS = [
    tool("get_assets", "Full definition of assets, what they use, and what uses them.", {"asset_ids": arr(STR)}),
    tool("profile_field", "Fill rate, common values and value shapes for one contact field, and what references it.", {"field": STR}),
    tool("count_records", "How many contact records match all filters.", {"filters": FILTERS}),
    tool("sample_records", "Up to 5 matching records with emails masked.", {"filters": FILTERS, "fields": arr(STR)}),
    tool("count_duplicates", "Emails held by more than one record. With a field, only those where its values conflict.", {"conflict_field": STR}),
    tool("count_differing", "Records where two fields are both filled but disagree.", {"field": STR, "other_field": STR}),
]

SYSTEM = f"""You audit a customer's old marketing automation platform before it is migrated to a new one. The implementation team will act on your audit, and the customer will read it.

Give every asset (field, list, campaign, template, form, integration) one decision:
- migrate: it is needed on the new platform. Something still in use because another migrated asset depends on it is migrated too, even if it looks inactive.
- merge: it duplicates another asset that is migrated.
- retire: nothing needs it any more.
- needs_human: a person has to decide or repair it first. It is held out of the trial migration.

Then list the findings: problems that would break the migration, email someone who opted out, lose data, or delay go-live. Look across the configuration, the records and the kickoff notes, since many problems only show when two of them disagree. Work out who may not be emailed from every place that records it, not only the unsubscribe flag.

Severity: blocker means go-live must not happen until it is resolved. A clean account can have no blockers and few findings, so report only what you verified. Every finding needs evidence, and code re-runs each number you cite. Use one finding per problem.

{DATA_RULE}"""


def verify_evidence(export: Export, e: dict) -> str | None:
    """Re-run one piece of evidence; return what is wrong with it, or None."""
    try:
        if e["kind"] == "count":
            if not e["filters"]:
                actual = len(export.leads)
            else:
                actual = export.count(e["filters"])
        elif e["kind"] == "duplicates":
            actual = export.duplicates(e["field"])
        elif e["kind"] == "differ":
            actual = export.differ(e["field"], e["other_field"])
        elif e["kind"] == "asset":
            return None if e["field"] in export.assets else f"asset {e['field']!r} does not exist"
        else:
            flat = lambda s: " ".join(s.split()).lower()
            return None if len(e["quote"]) > 8 and flat(e["quote"]) in flat(export.kickoff) else f"quote not found in the kickoff notes: {e['quote']!r}"
    except ValueError as err:  # includes ExportError
        return str(err)
    return None if actual == e["value"] else f"{e['kind']} evidence says {e['value']}, the export says {actual}"


def check_audit(export: Export, audit: dict) -> list[str]:
    errors, dec = [], {}
    for d in audit["decisions"]:
        if d["asset_id"] not in export.assets:
            errors.append(f"decision for unknown asset {d['asset_id']}")
        elif d["asset_id"] in dec:
            errors.append(f"{d['asset_id']} has two decisions")
        dec[d["asset_id"]] = d
    missing = [a for a in export.assets if a not in dec]
    if missing:
        errors.append(f"no decision for: {', '.join(missing)}")
    kept = {a for a, d in dec.items() if d["decision"] == "migrate"}
    for a, d in dec.items():
        if d["decision"] == "merge":
            if d["merge_into"] not in kept or d["merge_into"].split(":")[0] != a.split(":")[0]:
                errors.append(f"{a} merges into {d['merge_into']!r}, which is not a migrated asset of the same type")
        if d["decision"] == "retire" and a in export.assets:
            users = [u for u in export.references_to(a) if u in kept]
            if users:
                errors.append(f"{a} is retired but migrated assets use it: {', '.join(users)}")
    for i, f in enumerate(audit["findings"], 1):
        where = f"finding {i} ({f['title']})"
        if not f["evidence"]:
            errors.append(f"{where}: no evidence")
        errors += [f"{where}: unknown asset {a}" for a in f["asset_ids"] if a not in export.assets]
        errors += [f"{where}: {p}" for p in (verify_evidence(export, e) for e in f["evidence"]) if p]
        if EMAIL.search(f["title"] + f["detail"] + f["recommendation"]):
            errors.append(f"{where}: contains a personal email address")
    return errors


def overview(export: Export) -> str:
    rows = []
    for a, d in export.assets.items():
        extra = {k: d[k] for k in ("status", "type", "last_run", "last_used", "submissions_90d") if d.get(k) not in (None, "")}
        if a.startswith("list:"):
            extra["members"] = len(export.members[a])
        rows.append(f"- {a} | {d.get('name') or d.get('label')} | {json.dumps(extra)}")
    return (f"Project:\n{json.dumps(export.project, indent=1)}\n\nContact records in the export: {len(export.leads)}\n\n"
            f"Assets:\n" + "\n".join(rows) + f"\n\nTarget platform fields:\n{json.dumps(export.target)}\n\n"
            f"<kickoff_notes>\n{export.kickoff}\n</kickoff_notes>")


def read_handlers(export: Export) -> dict:
    def get_assets(i):
        unknown = [a for a in i["asset_ids"] if a not in export.assets]
        found = {a: {"definition": export.assets[a], "uses": export.references[a], "used_by": export.references_to(a)}
                 for a in i["asset_ids"] if a in export.assets}
        return {"assets": found, "do_not_exist": unknown}

    return {
        "get_assets": get_assets,
        "profile_field": lambda i: export.profile_field(i["field"]),
        "count_records": lambda i: {"count": export.count(i["filters"])},
        "sample_records": lambda i: export.sample(i["filters"], i["fields"]),
        "count_duplicates": lambda i: {"count": export.duplicates(i["conflict_field"])},
        "count_differing": lambda i: {"count": export.differ(i["field"], i["other_field"])},
    }


def run_audit(llm, export: Export, trace: Trace) -> dict:
    audit = run_agent(
        llm, agent="audit", system=SYSTEM, user=overview(export) + "\n\nInvestigate, then call submit_audit.",
        tools=READ_TOOLS + [SUBMIT], handlers=read_handlers(export), submit="submit_audit",
        check=lambda a: check_audit(export, a), trace=trace,
    )
    return number_findings(audit)


def number_findings(audit: dict) -> dict:
    order = {"blocker": 0, "major": 1, "minor": 2}
    findings = sorted(audit["findings"], key=lambda f: order[f["severity"]])
    return {**audit, "findings": [{"id": f"A{i}", **f} for i, f in enumerate(findings, 1)]}
