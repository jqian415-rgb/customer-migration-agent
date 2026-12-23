import json

import pytest

from evals import faults
from evals.score import score
from evals.generate import ROOT
from migration_agent import rules
from migration_agent.audit import check_audit, verify_evidence
from migration_agent.export import ExportError, mask
from migration_agent.memo import best_verdict
from migration_agent.plan import check_plan, preview
from migration_agent.transforms import apply
from migration_agent.trial import run_trial


@pytest.mark.parametrize("name,raw,want", [
    ("parse_money", "$1.2M", (1_200_000, None)), ("parse_money", "850K", (850_000, None)), ("parse_money", "1,200,000", (1_200_000, None)),
    ("parse_money", "n/a", (None, "blank")), ("parse_money", "lots", (None, "not an amount")),
    ("country_iso2", "Deutschland", ("DE", None)), ("country_iso2", "EMEA", (None, "unknown country")),
    ("date_us", "03/25/2026", ("2026-03-25", None)), ("date_us", "25/03/2026", (None, "not a valid date")),
    ("date_flexible", "25/03/2026", ("2026-03-25", None)), ("date_flexible", "03/25/2026", ("2026-03-25", None)),
    ("date_flexible", "03/04/2026", (None, "ambiguous day/month order")), ("date_iso", "2026-02-30", (None, "not a valid date")),
    ("copy", "", (None, None)), ("truncate_255", "x" * 300, ("x" * 255, "cut to 255 characters")),
])
def test_transforms(name, raw, want):
    assert apply(name, raw) == want


def test_masking_and_queries(export):
    assert mask("write to jo.smith@example.com now") == "write to j***@example.com now"
    assert "@example" in json.dumps(export.sample([], ["email"]))
    assert all("***@" in r["email"] for r in export.sample([], ["email"]))
    assert "***@" in json.dumps(export.profile_field("email")["top_values"])
    with pytest.raises(ExportError):
        export.count([{"field": "nope", "op": "eq", "value": "1"}])
    with pytest.raises(ExportError):
        export.count([{"field": "email", "op": "regex", "value": "("}])


def test_planted_counts_match_the_export(export):
    key = {i["id"]: i for i in json.loads((ROOT / "evals/keys/larkfield.json").read_text())["issues"]}
    f = lambda field, op, value="": {"field": field, "op": op, "value": value}
    assert export.duplicates("unsubscribed") == key["K01"]["count"]
    assert export.count([f("", "in_list", "L-104"), f("unsubscribed", "eq", "false")]) == key["K02"]["count"]
    assert export.count([f("eu_email_pref", "eq", "No"), f("unsubscribed", "eq", "false")]) == key["K03"]["count"]
    assert export.differ("industry", "Industry__c") == key["K09"]["count"]


def test_suppression_detector(export, control):
    assert set(export.suppression_candidates) == {"field:unsubscribed", "field:email_invalid", "field:marketing_suspended", "field:eu_email_pref", "list:L-104"}
    assert set(control.suppression_candidates) == {"field:unsubscribed", "field:email_invalid"}


def test_evidence_is_recomputed(export):
    ev = rules._ev("count", [rules._f("dob", "not_blank")], value=117)
    assert verify_evidence(export, ev) is None
    assert "the export says 117" in verify_evidence(export, ev | {"value": 118})
    assert "not found" in verify_evidence(export, rules._ev("quote", quote="we have 5 million contacts"))


def test_audit_check_protects_dependencies(export, good):
    audit, _ = good
    assert check_audit(export, audit) == []
    next(d for d in audit["decisions"] if d["asset_id"] == "campaign:C-211")["decision"] = "retire"
    assert any("C-211 is retired but migrated assets use it: campaign:C-210" in e for e in check_audit(export, audit))
    audit["decisions"].pop()
    assert any("no decision for" in e for e in check_audit(export, audit))


def test_plan_checks(export, good):
    audit, plan = good
    assert check_plan(export, audit, plan) == []
    live = plan["go_live_date"]
    plan["go_live_date"] = plan["phases"][5]["end"] = plan["phases"][5]["start"] = "2026-11-25"
    assert any("blackout" in e for e in check_plan(export, audit, plan))
    plan["go_live_date"] = plan["phases"][5]["end"] = plan["phases"][5]["start"] = live
    plan["phases"][0]["owner"] = "Somebody Else"
    plan["suppression_sources"].pop()
    errors = " ".join(check_plan(export, audit, plan))
    assert "not on the project team" in errors and "looks like an opt-out source" in errors


def test_preview_masks_emails(export):
    assert "@" not in json.dumps(preview(export, "email", "country", "country_iso2")["examples"])
    assert preview(export, "country", "country", "country_iso2")["failed"] == 5


def test_every_injected_fault_is_noticed():
    clean, out = faults.run()
    assert clean == []
    assert [n for n, (hard, soft) in out.items() if not hard and not soft] == []
    assert [n for n, (hard, _) in out.items() if not hard] == ["Legal list ruled out as 'internal'"]


def test_ruled_out_source_needs_a_person(export, good):
    audit, plan = good
    faults.PLAN_FAULTS["Legal list ruled out as 'internal'"](audit, plan, None)
    cap, why = best_verdict(audit, plan, run_trial(export, audit, plan), True)
    assert cap == "conditional_go" and any("23 contacts" in w for w in why)


def test_trial_is_repeatable_and_matches_the_key(export, good, tmp_path):
    audit, plan = good
    a = run_trial(export, audit, plan, tmp_path / "a.db")
    assert a == run_trial(export, audit, plan, tmp_path / "a.db")
    key = json.loads((ROOT / "evals/keys/larkfield.json").read_text())
    s = score(audit, key, None, tmp_path / "a.db")
    assert (s["optout_leaks"], s["wrongly_suppressed"], s["wrongly_retired"]) == (0, 0, [])
    assert s["contacts"] == [1200, 1200]
