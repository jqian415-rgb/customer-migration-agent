import json
from types import SimpleNamespace as NS

import pytest

from conftest import FakeLLM, call, reply
from evals.generate import ROOT
from migration_agent import rules
from migration_agent.audit import READ_TOOLS, SUBMIT as SUBMIT_AUDIT
from migration_agent.llm import LLM, RefusalError, SchemaError
from migration_agent.loop import AgentGaveUp, Trace, run_agent
from migration_agent.memo import SUBMIT as SUBMIT_MEMO, best_verdict, check_memo, facts
from migration_agent.plan import MAPPING_PROPS, PREVIEW, SUBMIT as SUBMIT_PLAN
from migration_agent.repair import RERUN, SUBMIT as SUBMIT_DIAGNOSIS, run_repair
from migration_agent.workflow import GateError, Run, approve_plan, make_plan, run_trial_stage, sign, write_memo

LARK, PINE = str(ROOT / "examples/larkfield"), str(ROOT / "examples/pinebrook")


def loop(llm, check=lambda i: [], **kw):
    return run_agent(llm, agent="t", system="s", user="u", tools=[], handlers={"look": lambda i: {"n": 1 // i["d"]} if i["d"] else int("x")},
                     submit="submit", check=check, trace=Trace(), **kw)


def test_loop_rejects_then_accepts():
    llm = FakeLLM(reply(call("submit", {"v": 1})), reply(call("submit", {"v": 2})))
    assert loop(llm, check=lambda i: [] if i["v"] == 2 else ["v must be 2"]) == {"v": 2}
    result = llm.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] and "v must be 2" in result["content"]


def test_loop_never_accepts_a_failing_submission():
    with pytest.raises(AgentGaveUp):
        loop(FakeLLM(*[reply(call("submit", {}))] * 9), check=lambda i: ["bad"])


def test_loop_does_not_run_a_cut_off_call_and_answers_every_call():
    llm = FakeLLM(reply(call("submit", {"v": 1}), stop="max_tokens"), reply(call("look", {"d": 0}), call("nope", {})), reply(NS(type="text", text="hm"), stop="end_turn"), reply(call("submit", {"v": 3})))
    assert loop(llm) == {"v": 3}
    assert "cut off" in llm.requests[1]["messages"][-1]["content"][0]["content"]
    assert [r["is_error"] for r in llm.requests[2]["messages"][-1]["content"]] == [True, True]
    for before, after in zip(llm.requests, llm.requests[1:]):  # history is only ever appended to
        assert after["messages"][: len(before["messages"])] == before["messages"]


class Client:
    """Stands in for anthropic.Anthropic."""

    def __init__(self, *stops):
        self.stops, self.kwargs = list(stops), []
        self.beta = NS(messages=self)
        self.messages = self

    def stream(self, **kw):
        self.kwargs.append(kw)
        r = reply(stop=self.stops.pop(0))
        return _Stream(r)


class _Stream:
    def __init__(self, r): self.r = r
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def get_final_message(self): return self.r


def test_llm_stop_reasons_and_request_shape():
    import inspect

    import anthropic

    c = Client("schema_enforcement_failed", "tool_use")
    llm = LLM(client=c)
    assert llm.create(system="s", messages=[], tools=[]).stop_reason == "tool_use" and llm.usage.calls == 2
    accepted = inspect.signature(anthropic.Anthropic(api_key="x").beta.messages.stream).parameters
    assert set(c.kwargs[0]) <= set(accepted)
    with pytest.raises(SchemaError):
        LLM(client=Client(*["schema_enforcement_failed"] * 2)).create(system="", messages=[], tools=[])
    with pytest.raises(RefusalError):
        LLM(client=Client("refusal")).create(system="", messages=[], tools=[])


def test_tool_schemas_are_strict():
    def walk(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
            for p in s["properties"].values():
                walk(p)
        if s.get("type") == "array":
            walk(s["items"])
    for t in READ_TOOLS + [SUBMIT_AUDIT, SUBMIT_PLAN, SUBMIT_MEMO, SUBMIT_DIAGNOSIS, RERUN, PREVIEW]:
        assert t["strict"]
        walk(t["input_schema"])


def test_repair_agent_fixes_mapping_but_cannot_rule_out_optouts(export, good):
    audit, plan = good
    for m in plan["field_mappings"]:
        if m["source"] == "notes":
            m["transform"] = "copy"
    fixed = {k: json.loads(json.dumps(plan[k])) for k in MAPPING_PROPS}
    next(m for m in fixed["field_mappings"] if m["source"] == "notes")["transform"] = "truncate_1000"
    cheat = json.loads(json.dumps(fixed))
    cheat["suppression_sources"] = [s for s in cheat["suppression_sources"] if s["asset_id"] != "list:L-104"]
    cheat["suppression_excluded"] = [{"asset_id": "list:L-104", "reason": "internal"}]

    def diagnose(req):
        shown = json.loads(req["messages"][-1]["content"][0]["content"])
        return reply(call("submit_diagnosis", {"summary": "ok", "diagnoses": [
            {"check_id": c, "cause": "c", "impact": "i", "next_step": "n", "owner": "Dana Whitfield", "status": "needs_customer"} for c in shown["warnings"]]}))

    llm = FakeLLM(reply(call("change_and_rerun", cheat | {"hold_assets": [], "why": "x"})),
                  reply(call("change_and_rerun", fixed | {"hold_assets": [], "why": "Notes too long"})), diagnose)
    out = run_repair(llm, export, audit, plan, Trace())
    refused = llm.requests[1]["messages"][-1]["content"][0]
    assert refused["is_error"] and "only the approved plan can rule out" in refused["content"]
    assert out["first_trial"]["hard_failures"] == ["type_validity"] and out["trial"]["hard_failures"] == []
    assert [c["mapping_sections"] for c in out["changes"]] == [["field_mappings"]]
    assert plan["field_mappings"] != out["plan"]["field_mappings"]


def test_memo_checks(export, good):
    audit, plan = good
    out = rules.repair_rules(export, audit, plan)
    cap, why = best_verdict(audit, plan, out["trial"], True)
    assert cap == "conditional_go"
    fact = facts(export, audit, plan, out["trial"], out["diagnoses"], [])
    memo = rules.memo_rules(export, fact, cap, why)
    assert check_memo(export, fact, cap, memo) == []
    memo["verdict"], memo["headline"] = "go", "All 98765 contacts are ready."
    memo["reasons"].append({"text": "Looks good", "sources": ["vibes"]})
    errors = " ".join(check_memo(export, fact, cap, memo))
    assert "not allowed" in errors and "98765" in errors and "unknown source vibes" in errors


def test_human_gates(tmp_path):
    run = make_plan(PINE, str(tmp_path / "r"))
    with pytest.raises(GateError, match="not been approved"):
        run_trial_stage(run)
    with pytest.raises(GateError, match="not on the project team"):
        approve_plan(run, "Claude")
    approve_plan(run, "Morgan Lee")
    assert run_trial_stage(run)["verdict"] == "go"
    plan = run.load("plan.json")
    plan["go_live_reason"] = "edited by hand"
    run.save("plan.json", plan)
    with pytest.raises(GateError, match="changed after it was approved"):
        sign(run, "Iris Chen", "go")
    assert write_memo(run)["verdict"] == "conditional_go"
    approve_plan(run, "Morgan Lee")
    assert write_memo(run)["verdict"] == "go"
    sign(run, "Iris Chen", "go")
    with pytest.raises(GateError, match="already holds a run"):
        make_plan(PINE, str(tmp_path / "r"))


def test_no_go_cannot_be_signed_as_go(tmp_path):
    run = make_plan(LARK, str(tmp_path / "r"))
    approve_plan(run, "Morgan Lee")
    assert run_trial_stage(run)["verdict"] == "no_go"
    with pytest.raises(GateError, match="memo says no go"):
        sign(run, "Lena Ortiz", "go", "ship it")
    sign(run, "Lena Ortiz", "no_go")
    assert not [e for e in run.path("4-go-no-go.md").read_text().split() if "@example" in e]
