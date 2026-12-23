"""Trial migration into a local SQLite file, then reconciliation.

No model is involved here. `run_trial` executes the plan exactly as written and
`reconcile` compares the result with the source export. Opt-outs are worked out
again from the source instead of trusting the plan, because a mistake in the
plan is precisely what this step has to catch. Nothing is ever sent.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from .export import TOKEN, Export
from .transforms import apply, type_error

HARD, SOFT = "hard", "soft"


def target_spec(export: Export, name: str) -> dict | None:
    if name.startswith("custom.") and len(name) > 7:
        return {"type": "text", "max_len": 255}
    return export.target["fields"].get(name)


def decisions(audit: dict) -> dict[str, dict]:
    return {d["asset_id"]: d for d in audit["decisions"]}


def _suppressed_by_plan(export: Export, plan: dict) -> set[str]:
    """Record ids the plan's own suppression sources mark as opted out."""
    out: set[str] = set()
    for s in plan["suppression_sources"]:
        if s["asset_id"].startswith("list:"):
            out |= export.members[s["asset_id"]]
        else:
            f = s["asset_id"].split(":", 1)[1]
            bad = {v.strip().lower() for v in s["opted_out_values"]}
            out |= {r["id"] for r in export.leads if r[f].strip().lower() in bad}
    return out


def _survivor(group: list[dict], rule: str) -> list[dict]:
    """The group's records, winner first."""
    if rule == "oldest":
        return sorted(group, key=lambda r: r.get("created_at", ""))
    if rule == "most_complete":
        return sorted(group, key=lambda r: -sum(bool(v) for v in r.values()))
    return sorted(group, key=lambda r: r.get("updated_at", ""), reverse=True)


def build(export: Export, audit: dict, plan: dict) -> dict:
    """Apply the plan in memory. Returns contacts, lists, workflows, templates and losses."""
    suppressed = _suppressed_by_plan(export, plan)
    by_target: dict[str, list[dict]] = defaultdict(list)
    for m in plan["field_mappings"]:  # order within a target is priority
        by_target[m["target"]].append(m)

    contacts, losses, overwritten = {}, defaultdict(Counter), Counter()
    for email, group in export.by_email.items():
        if not email:
            losses["email"]["record without an email"] += len(group)
            continue
        ranked = _survivor(group, plan["dedupe"]["survivor"])
        row: dict = {}
        for target, maps in by_target.items():
            chosen, problem = None, None
            for lead in ranked:
                for m in maps:
                    value, why = apply(m["transform"], lead[m["source"]])
                    if value is None and why in (None, "blank"):
                        continue
                    if chosen is None and value is not None:
                        chosen, problem = value, why
                    elif value is None:
                        problem = problem or why
                    elif value != chosen and lead is ranked[0]:
                        overwritten[target] += 1
            if problem:
                losses[target][problem] += 1
            row[target] = chosen
        if plan["dedupe"]["opt_out_rule"] == "any":
            out = any(r["id"] in suppressed for r in group)
        else:
            out = ranked[0]["id"] in suppressed
        row["email_subscribed"] = not out
        contacts[email] = row

    dec = decisions(audit)
    keep = {a for a, d in dec.items() if d["decision"] == "migrate"}
    merged = {a: d["merge_into"] for a, d in dec.items() if d["decision"] == "merge"}
    source_to_target = {m["source"]: m["target"] for m in plan["field_mappings"]}
    supp_fields = {s["asset_id"] for s in plan["suppression_sources"]}

    lists = {}
    for lid in sorted(a for a in keep if a.startswith("list:")):
        ids = set(export.members[lid])
        for src, dst in merged.items():
            if dst == lid:
                ids |= export.members[src]
        lists[lid] = {r["email"].strip().lower() for r in export.leads if r["id"] in ids}

    def resolve(ref: str) -> tuple[str | None, str | None]:
        """(new reference, reason it is broken)"""
        if ref.startswith("field:"):
            f = ref.split(":", 1)[1]
            if ref in supp_fields:
                return "email_subscribed", None
            if f in source_to_target:
                return source_to_target[f], None
            return None, "field is not migrated" if ref in export.assets else "field does not exist"
        if ref not in export.assets:
            return None, "does not exist in the old system"
        ref = merged.get(ref, ref)
        return (ref, None) if ref in keep else (None, f"decision is {dec[ref]['decision']}")

    broken, assets = [], {}
    for aid in sorted(keep):
        if aid.startswith(("field:", "list:")):
            continue
        links = {}
        for ref in export.references[aid]:
            new, why = resolve(ref)
            links[ref] = new
            if why:
                broken.append({"asset_id": aid, "reference": ref, "reason": why})
        assets[aid] = {"source": export.assets[aid], "links": links, "state": "paused"}
    return {"contacts": contacts, "lists": lists, "assets": assets, "broken": broken,
            "losses": {k: dict(v) for k, v in losses.items()}, "overwritten": dict(overwritten), "keep": keep}


def write_db(result: dict, path: Path) -> None:
    path.unlink(missing_ok=True)
    cols = sorted({c for r in result["contacts"].values() for c in r} - {"email"})
    q = lambda c: '"' + c.replace('"', '""') + '"'
    con = sqlite3.connect(path)
    try:
        con.execute(f"create table contacts (email text primary key, {', '.join(map(q, cols))})")
        con.executemany(f"insert into contacts values ({','.join('?' * (len(cols) + 1))})",
                        [[e] + [r.get(c) for c in cols] for e, r in result["contacts"].items()])
        con.execute("create table list_members (list_id text, email text)")
        con.executemany("insert into list_members values (?,?)", [(l, e) for l, es in result["lists"].items() for e in sorted(es)])
        con.execute("create table assets (id text primary key, state text, definition text, links text)")
        con.executemany("insert into assets values (?,?,?,?)",
                        [(a, v["state"], json.dumps(v["source"]), json.dumps(v["links"])) for a, v in result["assets"].items()])
        con.commit()
    finally:
        con.close()


def reconcile(export: Export, audit: dict, plan: dict, result: dict) -> list[dict]:
    checks: list[dict] = []

    def add(id, gate, problems: int, expected, actual, detail="", items=()):
        status = "pass" if not problems else ("fail" if gate == HARD else "warn")
        checks.append({"id": id, "gate": gate, "status": status, "problems": problems, "expected": expected,
                       "actual": actual, "detail": detail, "items": list(items)[:20]})

    contacts = result["contacts"]
    source_emails = {e for e in export.by_email if e}
    add("record_parity", HARD, len(source_emails ^ set(contacts)), len(source_emails), len(contacts),
        f"{len(export.leads)} source records hold {len(source_emails)} distinct emails")

    covered = {f"field:{m['source']}" for m in plan["field_mappings"]} | {f"field:{d['source']}" for d in plan["dropped_fields"]}
    covered |= {s["asset_id"] for s in plan["suppression_sources"]}
    uncovered = [f"field:{f}" for f in export.field_ids if f"field:{f}" not in covered]
    add("field_coverage", HARD, len(uncovered), "every field mapped, dropped with a reason, or used for opt-outs",
        f"{len(uncovered)} fields not covered", items=uncovered)

    bad_types = Counter()
    for row in contacts.values():
        for t, v in row.items():
            if t != "email_subscribed":
                spec = target_spec(export, t)
                err = type_error(v, spec) if spec else "field does not exist in the target"
                if err:
                    bad_types[f"{t}: {err}"] += 1
    add("type_validity", HARD, sum(bad_types.values()), "every value fits its target field",
        f"{sum(bad_types.values())} values do not fit", items=[f"{k} ({n})" for k, n in bad_types.most_common()])

    # Opt-outs, re-derived from the source.
    used = {s["asset_id"] for s in plan["suppression_sources"]}
    excluded = {s["asset_id"] for s in plan["suppression_excluded"]}
    unreviewed = [a for a in export.suppression_candidates if a not in used | excluded]
    add("suppression_sources_reviewed", HARD, len(unreviewed), "every field or list that looks like an opt-out source is used or ruled out",
        f"{len(unreviewed)} not reviewed", items=unreviewed)
    leaked: dict[str, int] = {}
    must: set[str] = set()
    for src in [a for a in export.suppression_candidates if a not in excluded]:
        people = export.opted_out_by(src)
        must |= people
        n = sum(1 for e in people if contacts.get(e, {}).get("email_subscribed", False))
        if n:
            leaked[src] = n
    leaks = sum(1 for e in must if contacts.get(e, {}).get("email_subscribed", False))
    add("optout_parity", HARD, leaks, f"{len(must)} opted-out contacts stay opted out", f"{leaks} would become mailable",
        items=[f"{k}: {n} contacts" for k, n in leaked.items()])
    ruled_out = {a: sum(1 for e in export.opted_out_by(a) if contacts.get(e, {}).get("email_subscribed", False)) for a in excluded if a in export.suppression_candidates}
    ruled_out = {a: n for a, n in ruled_out.items() if n}
    add("ruled_out_optouts", SOFT, sum(ruled_out.values()), "ruling out an opt-out source makes nobody mailable",
        f"{sum(ruled_out.values())} contacts become mailable because their source was ruled out", items=[f"{a}: {n} contacts" for a, n in ruled_out.items()])
    planned = {r["email"].strip().lower() for r in export.leads if r["id"] in _suppressed_by_plan(export, plan)}
    # A source the plan found that the name-based detector missed counts as support.
    extra = {"suppression_sources": [x for x in plan["suppression_sources"] if x["asset_id"] not in export.suppression_candidates]}
    extra_ids = _suppressed_by_plan(export, extra)
    must_or_extra = must | {r["email"].strip().lower() for r in export.leads if r["id"] in extra_ids}
    over = sum(1 for e, r in contacts.items() if not r["email_subscribed"] and e not in must_or_extra)
    add("no_over_suppression", HARD, over, "nobody is opted out without a source saying so", f"{over} contacts opted out without support",
        f"plan suppresses {len(planned)} contacts")

    gaps = []
    dec = decisions(audit)
    for lid, emails in result["lists"].items():
        want = {r["email"].strip().lower() for r in export.leads if r["id"] in export.members[lid]}
        if not want <= emails & set(contacts):
            gaps.append(f"{lid}: {len(want - (emails & set(contacts)))} members missing")
    add("list_membership", HARD, len(gaps), f"{len(result['lists'])} migrated lists keep their members", f"{len(gaps)} lists short", items=gaps)

    add("broken_references", HARD, len(result["broken"]), "every migrated asset finds what it uses", f"{len(result['broken'])} broken",
        items=[f"{b['asset_id']} -> {b['reference']}: {b['reason']}" for b in result["broken"]])
    loops = export.loops({a for a in result["keep"] if a.startswith("campaign:")})
    add("automation_loops", HARD, len(loops), "no migrated campaigns trigger each other in a circle", f"{len(loops)} loops",
        items=[" -> ".join(c + [c[0]]) for c in loops])

    lost = {t: sum(v.values()) for t, v in result["losses"].items()}
    add("value_fidelity", SOFT, sum(lost.values()), "no value is lost or cut in conversion", f"{sum(lost.values())} contacts affected",
        items=[f"{t}: {why} ({n})" for t, v in result["losses"].items() for why, n in v.items()])
    add("field_conflicts", SOFT, sum(result["overwritten"].values()), "merged source fields agree",
        f"{sum(result['overwritten'].values())} values overridden by a higher-priority field",
        items=[f"{t} ({n})" for t, n in result["overwritten"].items()])

    blanks = []
    for aid in (a for a in result["assets"] if a.startswith("template:")):
        t = export.assets[aid]
        for m in TOKEN.finditer(t["subject"] + " " + t["body"]):
            new = result["assets"][aid]["links"].get(f"field:{m.group(1)}")
            if new and m.group(2) is None:
                n = sum(1 for r in contacts.values() if r.get(new) in (None, ""))
                if n:
                    blanks.append(f"{aid} {m.group(0)}: blank for {n} of {len(contacts)} contacts, no default text")
    add("template_tokens", SOFT, len(set(blanks)), "personalised text always has a value or a default", f"{len(set(blanks))} tokens can render blank",
        items=dict.fromkeys(blanks))
    held = [a for a, d in dec.items() if d["decision"] == "needs_human"]
    add("held_assets", SOFT, len(held), "every asset has a decision", f"{len(held)} waiting for a person", items=held)
    return checks


def run_trial(export: Export, audit: dict, plan: dict, db_path: Path | None = None) -> dict:
    result = build(export, audit, plan)
    if db_path:
        write_db(result, db_path)
    checks = reconcile(export, audit, plan, result)
    return {
        "checks": checks,
        "hard_failures": [c["id"] for c in checks if c["status"] == "fail"],
        "warnings": [c["id"] for c in checks if c["status"] == "warn"],
        "totals": {
            "source_records": len(export.leads), "target_contacts": len(result["contacts"]),
            "opted_out": sum(not r["email_subscribed"] for r in result["contacts"].values()),
            "assets_migrated": len(result["assets"]) + len(result["lists"]),
        },
    }
