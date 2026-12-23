"""Stage 2: field mapping, opt-out sources and the phased rollout plan."""

from __future__ import annotations

import json
from datetime import date

from .audit import READ_TOOLS, overview, read_handlers
from .export import Export
from .loop import DATA_RULE, STR, Trace, arr, enum, obj, run_agent, tool
from .transforms import TRANSFORMS, apply, type_error
from .trial import decisions, target_spec

PHASES = ["foundation", "data", "rebuild", "trial", "warmup", "cutover", "hypercare"]
MAPPINGS = arr(obj({"source": {**STR, "description": "Source field id without prefix."},
                    "target": {**STR, "description": "Target field, or custom.<name>."},
                    "transform": enum(*TRANSFORMS), "reason": STR}))
DROPPED = arr(obj({"source": STR, "reason": STR}))
SOURCES = arr(obj({"asset_id": {**STR, "description": "field:... or list:..."},
                   "opted_out_values": {**arr(STR), "description": "Field values that mean do not email. Empty for a list."}, "reason": STR}))
EXCLUDED = arr(obj({"asset_id": STR, "reason": STR}))
DEDUPE = obj({"survivor": enum("most_recent", "oldest", "most_complete"),
              "opt_out_rule": {**enum("any", "survivor"), "description": "any: opted out if any duplicate is. survivor: use the kept record only."}, "reason": STR})
MAPPING_PROPS = {"field_mappings": MAPPINGS, "dropped_fields": DROPPED, "suppression_sources": SOURCES, "suppression_excluded": EXCLUDED, "dedupe": DEDUPE}
SUBMIT = tool("submit_plan", "Deliver the finished migration plan.", {
    **MAPPING_PROPS,
    "go_live_date": {**STR, "description": "YYYY-MM-DD"},
    "go_live_reason": STR,
    "phases": arr(obj({
        "kind": enum(*PHASES), "name": STR, "start": STR, "end": STR, "owner": STR, "exit_criteria": STR,
        "tasks": arr(obj({"id": STR, "title": STR, "owner": STR, "depends_on": arr(STR)})),
    })),
    "risks": arr(obj({"title": STR, "likelihood": enum("low", "medium", "high"), "impact": enum("low", "medium", "high"), "owner": STR, "mitigation": STR})),
    "open_questions": arr(obj({"question": STR, "owner": STR, "due": STR, "blocks_go_live": {"type": "boolean"}})),
})
PREVIEW = tool("preview_mapping", "Run one mapping over every record and report how many values convert, fail or do not fit the target.",
               {"source": STR, "target": STR, "transform": enum(*TRANSFORMS)})

SYSTEM = f"""You write the migration plan for a customer moving to a new marketing platform, based on an audit that is already done. A person on the implementation team approves the plan before anything runs.

Mapping: give every source field exactly one destination: a target field, a drop with a reason, or an opt-out source. Two source fields may share a target; the first one listed wins when both have a value. Use preview_mapping to pick transforms by how the values actually convert.

Opt-outs: email_subscribed is set only from suppression_sources, so list every field and list that records an opt-out. Rule out a lookalike in suppression_excluded, with the reason.

Rollout: use each phase kind once, in this order: {', '.join(PHASES)}. The customer keeps sending from the old platform until cutover. Warm-up must leave time to raise sending volume gradually on the new domain. Cutover ends on the go-live date. If the date the customer asked for cannot work, choose one that does and explain it in go_live_reason. Owners are people from the project team, spelled exactly; use UNASSIGNED when nobody fits, and add an open question about it.

Every blocker in the audit must be dealt with by a task, a risk or an open question. Keep tasks to the ones someone will actually be asked about in a weekly status call.

{DATA_RULE}"""


def check_mapping(export: Export, audit: dict, plan: dict) -> list[str]:
    errors, dec = [], decisions(audit)
    mapped = [m["source"] for m in plan["field_mappings"]]
    dropped = [d["source"] for d in plan["dropped_fields"]]
    supp = [s["asset_id"] for s in plan["suppression_sources"]]
    for f in mapped + dropped + [s.split(":", 1)[1] for s in supp if s.startswith("field:")]:
        if f not in export.field_ids:
            errors.append(f"unknown source field {f}")
    for f in export.field_ids:
        n = mapped.count(f) + dropped.count(f)
        if n > 1 or (n == 0 and f"field:{f}" not in supp):
            errors.append(f"field {f} has {n} destinations; it needs exactly one")
        if f in mapped and dec[f"field:{f}"]["decision"] in ("retire", "needs_human"):
            errors.append(f"field {f} is mapped, but the audit decision is {dec[f'field:{f}']['decision']}")
    for m in plan["field_mappings"]:
        if m["target"] == "email_subscribed":
            errors.append("email_subscribed is set from suppression_sources and cannot be mapped")
        elif not target_spec(export, m["target"]):
            errors.append(f"target field {m['target']} does not exist")
        if m["transform"] not in TRANSFORMS:
            errors.append(f"unknown transform {m['transform']}")
    if not any(m["source"] == "email" and m["target"] == "email" and m["transform"] == "lowercase" for m in plan["field_mappings"]):
        errors.append("map email to email with the lowercase transform")
    for s in plan["suppression_sources"]:
        if s["asset_id"] not in export.assets or not s["asset_id"].startswith(("field:", "list:")):
            errors.append(f"unknown opt-out source {s['asset_id']}")
        elif s["asset_id"].startswith("field:") and not s["opted_out_values"]:
            errors.append(f"{s['asset_id']}: say which values mean opted out")
    ruled = set(supp) | {e["asset_id"] for e in plan["suppression_excluded"]}
    for a in export.suppression_candidates:
        if a not in ruled:
            errors.append(f"{a} looks like an opt-out source; use it or rule it out with a reason")
    return errors


def _day(s: str) -> date | None:
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def check_rollout(export: Export, plan: dict) -> list[str]:
    errors, people = [], set(export.team) | {"UNASSIGNED"}
    phases = plan["phases"]
    if [p["kind"] for p in phases] != PHASES:
        errors.append(f"phases must be exactly, in order: {', '.join(PHASES)}")
    prev_start, prev_end = None, None
    for p in phases:
        s, e = _day(p["start"]), _day(p["end"])
        if not s or not e or s > e:
            errors.append(f"phase {p['name']}: bad dates")
            continue
        if prev_start and s < prev_start:
            errors.append(f"phase {p['name']} starts before the phase it follows")
        if p["kind"] == "cutover":
            if prev_end and s < prev_end:
                errors.append("cutover starts before warm-up has ended")
            if p["end"] != plan["go_live_date"]:
                errors.append("cutover must end on go_live_date")
            hit = next((w for w in export.project.get("blackout_windows", []) if p["start"] <= w["end"] and p["end"] >= w["start"]), None)
            if hit:
                errors.append(f"cutover overlaps the blackout {hit['start']} to {hit['end']}")
        prev_start, prev_end = s, e
    live, kick = _day(plan["go_live_date"]), _day(export.project["kickoff_date"])
    if not live or live <= kick:
        errors.append("go_live_date must be a date after kickoff")
    if phases and _day(phases[0]["start"]) and _day(phases[0]["start"]) < kick:
        errors.append("the first phase starts before kickoff")
    ids = [t["id"] for p in phases for t in p["tasks"]]
    if len(ids) != len(set(ids)):
        errors.append("task ids are not unique")
    seen: set[str] = set()
    for p in phases:
        for t in p["tasks"]:
            seen.add(t["id"])
        for t in p["tasks"]:
            errors += [f"task {t['id']} depends on {d}, which is not in this or an earlier phase" for d in t["depends_on"] if d not in seen or d == t["id"]]
    owned = [(f"phase {p['name']}", p["owner"]) for p in phases] + [(f"task {t['id']}", t["owner"]) for p in phases for t in p["tasks"]]
    owned += [(f"risk {r['title']}", r["owner"]) for r in plan["risks"]] + [(f"question {q['question']}", q["owner"]) for q in plan["open_questions"]]
    errors += [f"{what}: owner {who!r} is not on the project team" for what, who in owned if who not in people]
    if any(who == "UNASSIGNED" for what, who in owned if not what.startswith("question")) and not plan["open_questions"]:
        errors.append("work is UNASSIGNED but there is no open question about who owns it")
    errors += [f"question {q['question']}: bad due date" for q in plan["open_questions"] if not _day(q["due"])]
    return errors


def check_plan(export: Export, audit: dict, plan: dict) -> list[str]:
    return check_mapping(export, audit, plan) + check_rollout(export, plan)


def preview(export: Export, source: str, target: str, transform: str) -> dict:
    spec = target_spec(export, target)
    if source not in export.field_ids or not spec:
        raise ValueError(f"unknown source {source} or target {target}")
    out = {"converted": 0, "blank": 0, "failed": 0, "does_not_fit": 0, "examples": []}
    for r in export.leads:
        v, why = apply(transform, r[source])
        err = type_error(v, spec) if v is not None else None
        kind = "does_not_fit" if err else "blank" if v is None and why in (None, "blank") else "failed" if why else "converted"
        out[kind] += 1
        if kind in ("failed", "does_not_fit") and len(out["examples"]) < 6:
            out["examples"].append({"record": r["id"], "value": r[source][:60] if "@" not in r[source] else "(email)", "why": err or why})
    return out


def run_plan(llm, export: Export, audit: dict, trace: Trace) -> dict:
    handlers = read_handlers(export) | {"preview_mapping": lambda i: preview(export, i["source"], i["target"], i["transform"])}
    transforms = "\n".join(f"- {k}: {d}" for k, (_, d) in TRANSFORMS.items())
    user = f"{overview(export)}\n\nTransforms:\n{transforms}\n\nAudit:\n{json.dumps(audit, ensure_ascii=False)}\n\nWrite the plan, then call submit_plan."
    return run_agent(llm, agent="plan", system=SYSTEM, user=user, tools=READ_TOOLS + [PREVIEW, SUBMIT], handlers=handlers,
                     submit="submit_plan", check=lambda p: check_plan(export, audit, p), trace=trace)
