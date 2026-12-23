"""Do the trial checks catch a bad plan? Break a good plan on purpose and see.

    python -m evals.faults

Starts from a hand-corrected plan for the larkfield export that passes every
hard check, injects one fault at a time, and records what the checks say.
"Blocked" means a hard check failed, so the verdict is no go. "Flagged" means a
warning that a person has to confirm before go-live.
"""

from __future__ import annotations

import copy
import sys

from migration_agent.export import Export
from migration_agent.rules import audit_rules, plan_rules
from migration_agent.trial import build, reconcile

from .generate import ROOT


def good_plan(export: Export) -> tuple[dict, dict]:
    audit = audit_rules(export)
    dec = {d["asset_id"]: d for d in audit["decisions"]}
    for a, reason in {"campaign:C-206": "Yearly survey, due in late October.", "template:T-307": "Used by the yearly survey."}.items():
        dec[a].update(decision="migrate", reason=reason)
    dec["campaign:C-202"].update(decision="merge", merge_into="campaign:C-201", reason="Second welcome for the same people.")
    for a in ("campaign:C-214", "integration:I-602"):
        dec[a].update(decision="retire", reason="Vendor switched off in May.")
    dec["template:T-308"].update(decision="retire", reason="Only used by the merged welcome campaign.")
    plan = plan_rules(export, audit)
    for m in plan["field_mappings"]:
        if m["source"] == "notes":
            m["transform"] = "truncate_1000"
        if m["source"] == "Industry__c":
            m["target"] = "industry"
    plan["field_mappings"].sort(key=lambda m: m["source"] != "Industry__c")  # Salesforce value wins
    return audit, plan


def _mapping(plan, source):
    return next(m for m in plan["field_mappings"] if m["source"] == source)


def _drop_source(asset):
    def f(audit, plan, result):
        plan["suppression_sources"] = [s for s in plan["suppression_sources"] if s["asset_id"] != asset]
    return f


def _drop_campaign_target(audit, plan, result):
    next(d for d in audit["decisions"] if d["asset_id"] == "template:T-303")["decision"] = "retire"


def _release_loop(audit, plan, result):
    for d in audit["decisions"]:
        if d["asset_id"] in ("campaign:C-207", "campaign:C-208", "campaign:C-209"):
            d["decision"] = "migrate"


# Faults in the plan are applied before the trial, faults in the result after it.
PLAN_FAULTS = {
    "EU preference not used as an opt-out source": _drop_source("field:eu_email_pref"),
    "Legal stop-contact list not used": _drop_source("list:L-104"),
    "Unsubscribe flag not used": _drop_source("field:unsubscribed"),
    "Opt-out taken from the newest duplicate only": lambda a, p, r: p["dedupe"].update(opt_out_rule="survivor"),
    "EU preference read the wrong way round": lambda a, p, r: next(s for s in p["suppression_sources"] if s["asset_id"] == "field:eu_email_pref").update(opted_out_values=["Yes"]),
    "Legal list ruled out as 'internal'": lambda a, p, r: (_drop_source("list:L-104")(a, p, r), p["suppression_excluded"].append({"asset_id": "list:L-104", "reason": "internal"})),
    "Country copied without conversion": lambda a, p, r: _mapping(p, "country").update(transform="copy"),
    "Revenue copied as text": lambda a, p, r: _mapping(p, "annual_revenue").update(transform="copy"),
    "Long notes not shortened": lambda a, p, r: _mapping(p, "notes").update(transform="copy"),
    "Score field forgotten": lambda a, p, r: p["field_mappings"].remove(_mapping(p, "lead_score")),
    "Template retired while a campaign sends it": _drop_campaign_target,
    "Looping campaigns released": _release_loop,
}
RESULT_FAULTS = {
    "25 contacts lost in the import": lambda a, p, r: [r["contacts"].pop(e) for e in list(r["contacts"])[:25]],
    "10 list members lost": lambda a, p, r: [r["lists"]["list:L-101"].remove(e) for e in sorted(r["lists"]["list:L-101"])[:10]],
    "One opted-out contact made mailable": lambda a, p, r: next(c for c in r["contacts"].values() if not c["email_subscribed"]).update(email_subscribed=True),
    "40 contacts opted out by mistake": lambda a, p, r: [c.update(email_subscribed=False) for c in [c for c in r["contacts"].values() if c["email_subscribed"]][:40]],
}


def run() -> tuple[list[str], dict[str, tuple[list[str], list[str]]]]:
    """Hard failures of the good plan, then (hard failures, new warnings) per fault."""
    export = Export(ROOT / "examples/larkfield")
    audit, plan = good_plan(export)
    pick = lambda checks, status: [c["id"] for c in checks if c["status"] == status]
    base = reconcile(export, audit, plan, build(export, audit, plan))
    out = {}
    for name, fault in (PLAN_FAULTS | RESULT_FAULTS).items():
        a, p = copy.deepcopy(audit), copy.deepcopy(plan)
        if name in PLAN_FAULTS:
            fault(a, p, None)
            r = build(export, a, p)
        else:
            r = build(export, a, p)
            fault(a, p, r)
        checks = reconcile(export, a, p, r)
        out[name] = pick(checks, "fail"), [c for c in pick(checks, "warn") if c not in pick(base, "warn")]
    return pick(base, "fail"), out


def main() -> int:
    clean, out = run()
    print(f"Good plan: {'passes every hard check' if not clean else 'FAILS ' + ', '.join(clean)}")
    for name, (hard, soft) in out.items():
        print(f"{'blocked' if hard else 'flagged' if soft else 'MISSED':8} {name}: {', '.join(hard or soft) or '-'}")
    print(f"{sum(bool(h) for h, _ in out.values())} blocked, {sum(bool(s and not h) for h, s in out.values())} flagged for a person, "
          f"{sum(not h and not s for h, s in out.values())} missed, of {len(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
